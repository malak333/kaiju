#include "Bot/KaijuBotController.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "City/RubblePile.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "KaijuUnits.h"
#include "Match/FallDanger.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterMovementComponent.h"

namespace
{
	/** Metres and seconds. Going slower than this for so long is being stuck. */
	constexpr double StuckWithin = 6.0;
	constexpr double StuckAfter = 1.4;
	constexpr double FreeingTime = 1.1;
	/** In thoughts */
	constexpr int32 MapEvery = 10;
	constexpr int32 WayEvery = 14;
	constexpr double LookForRubble = 170.0;
	constexpr double LandslideReach = 80.0;

	FVector2D Place(const AMonsterCharacter& Monster) { return FVector2D(Monster.GetActorLocation()) / Kaiju::Metre; }

	FVector2D Way2D(double Yaw) { return FVector2D(1.0, 0.0).GetRotated(Yaw); }

	FBotBody BodyOf(const AMonsterCharacter& Monster)
	{
		const UMonsterMovementComponent& Movement = *Monster.GetMonsterMovement();
		const FMonsterFight& Fight = Movement.GetFight();
		FBotBody Body;
		Body.At = Place(Monster);
		Body.Velocity = FVector2D(Movement.Velocity) / Kaiju::Metre;
		Body.Yaw = Monster.GetActorRotation().Yaw;
		Body.State = Fight.State;
		Body.Gear = Movement.GetMoveState().Gear;
		Body.Health = Monster.GetHealthShare();
		Body.Ultimate = Monster.GetUltimate();
		if (const FMonsterStrike* Strike = Fight.State == EMonsterState::Attacking ? Fight.Strike(Movement.GetFightStats()) : nullptr)
		{
			Body.bHeavy = Fight.Attack == EStrikeClass::Heavy;
			Body.ToBlow = Strike->WindUp + Strike->Active - Fight.StrikeTime;
		}
		return Body;
	}

	FBotReach ReachOf(const AMonsterCharacter& Monster)
	{
		const FMonsterFightStats& Stats = Monster.GetMonsterMovement()->GetFightStats();
		FBotReach Reach;
		if (!Stats.Light.IsEmpty() && !Stats.Heavy.IsEmpty())
		{
			Reach.Light = Stats.Light[0].Reach;
			Reach.Heavy = Stats.Heavy[0].Reach;
			Reach.HeavyArc = Stats.Heavy[0].HalfArc;
			Reach.HeavyWindUp = Stats.Heavy[0].WindUp;
		}
		Reach.Radius = FMath::Max(Monster.GetData()->Radius, Monster.GetData()->Back);
		return Reach;
	}
}

AKaijuBotController::AKaijuBotController()
{
	PrimaryActorTick.bCanEverTick = true;
}

AKaijuBotController* AKaijuBotController::Take(AMonsterCharacter& Monster, EBotLevel Level, int32 Seed)
{
	UWorld& World = *Monster.GetWorld();
	AKaijuBotController* Bot = World.SpawnActor<AKaijuBotController>();
	if (!Bot)
	{
		return nullptr;
	}
	const UKaijuMatchSubsystem* Match = World.GetSubsystem<UKaijuMatchSubsystem>();
	Bot->Level = Level;
	Bot->Skill = Match ? Match->GetData().Skill(Level) : FBotSkill();
	Bot->Mind = FBotMind(Seed);
	Bot->Possess(&Monster);
	Bot->WasAt = Place(Monster);

	FBotWalker Walker;
	Walker.Radius = Monster.GetData()->Radius;
	Walker.Height = Monster.GetData()->Height;
	const bool bRunner = Monster.GetMonsterMovement()->GetMoveStats().TopGear() > 0;
	// He walks through sheds. She would lose her gears on them, and on rubble.
	Walker.WeakCost = bRunner ? 9.0 : 1.6;
	Walker.RubbleCost = bRunner ? 4.0 : 1.2;
	Bot->Map.Survey(World, Walker);
	return Bot;
}

AMonsterCharacter* AKaijuBotController::FindRival() const
{
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	if (AMonsterCharacter* Rival = Match ? Match->RivalOf(Cast<AMonsterCharacter>(GetPawn())) : nullptr)
	{
		return Rival;
	}
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (*It != GetPawn())
		{
			return *It;
		}
	}
	return nullptr;
}

void AKaijuBotController::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	AMonsterCharacter* Mine = Cast<AMonsterCharacter>(GetPawn());
	if (!Mine)
	{
		return;
	}
	if (Mine->GetMonsterMovement()->IsHalted())
	{
		Push(*Mine, 0);
		Mine->GetMonsterMovement()->SetSprint(false);
		return;
	}
	// It thinks at its own pace, so it plays the same at any frame rate.
	for (Left += DeltaTime; Left >= KaijuBot::ThinkStep; Left -= KaijuBot::ThinkStep)
	{
		Think();
	}
	if (!Stick.IsNearlyZero())
	{
		Mine->AddMovementInput(FVector(Stick, 0.0));
	}
}

void AKaijuBotController::Think()
{
	AMonsterCharacter& Mine = *CastChecked<AMonsterCharacter>(GetPawn());
	const AMonsterCharacter* Rival = FindRival();
	if (!Rival || !Rival->GetData())
	{
		return;
	}
	if (Thoughts++ % MapEvery == 0)
	{
		Map.Refresh(*GetWorld());
	}
	Look(Mine, *Rival);
	const bool bGolem = Mine.GetMonsterMovement()->GetMoveStats().TopGear() == 0;
	Orders = KaijuBot::Think(Skill, Mind, Sight, bGolem);
	GetFree(Mine);
	Follow(Mine, *Rival);
	Mine.GetMonsterMovement()->SetSprint(Orders.bSprint);
	Push(Mine, Orders.Buttons);
}

void AKaijuBotController::Look(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival)
{
	const int32 Late = FMath::Max(0, FMath::RoundToInt(Skill.Reaction / KaijuBot::ThinkStep));
	Seen.Add(BodyOf(Rival));
	if (Seen.Num() > Late + 1)
	{
		Seen.RemoveAt(0, Seen.Num() - Late - 1, EAllowShrinking::No);
	}
	Sight.Me = BodyOf(Mine);
	Sight.Rival = Seen[0];
	// People see things late, but they know that things go on.
	const double Behind = (Seen.Num() - 1) * KaijuBot::ThinkStep;
	Sight.Rival.At += Sight.Rival.Velocity * Behind;
	if (Sight.Rival.ToBlow >= 0.0)
	{
		Sight.Rival.ToBlow -= Behind;
	}
	Sight.MyReach = ReachOf(Mine);
	Sight.RivalReach = ReachOf(Rival);
	Sight.bClear = Map.IsClear(Sight.Me.At, Map.NearestFree(Sight.Rival.At), false);
	LookAtCity(Mine, Rival);
}

void AKaijuBotController::LookAtCity(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival)
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (!City)
	{
		return;
	}
	const UMonsterData& Data = *Mine.GetData();
	const FFallDanger Danger = KaijuFalls::DangerAt(*GetWorld(), Sight.Me.At, Data.Radius + 3.0, Data.Height);
	const bool bNoticed = Danger && Danger.Building->GetFall().Time > Skill.Reaction;
	Sight.DangerId = bNoticed ? Danger.Building->GetUniqueID() : 0;
	Sight.DangerIn = Danger.TimeLeft;
	Sight.WayOut = Danger.WayOut;

	// The rest changes slowly.
	if (Thoughts % 5 != 0)
	{
		return;
	}
	Sight.Pile.Reset();
	if (const ARubblePile* Pile = City->NearestPile(Sight.Me.At, LookForRubble))
	{
		Sight.Pile = FVector2D(Pile->GetActorLocation()) / Kaiju::Metre;
	}
	Sight.Hammer.Reset();
	Sight.Wall.Reset();
	Sight.DamagedNear = 0;
	const FMonsterFightStats& Fight = Mine.GetMonsterMovement()->GetFightStats();
	const double Blow = Fight.Heavy.IsEmpty() ? 0.0 : Fight.Heavy[0].DamageAt(0);
	double NearestWall = 70.0;
	for (const ADestructibleBuilding* Building : City->GetBuildings())
	{
		if (!Building || !Building->IsStanding())
		{
			continue;
		}
		const FFootprint& Footprint = Building->GetFootprint();
		const double Away = Footprint.Distance(Sight.Me.At);
		Sight.DamagedNear += Building->GetState() == EBuildingState::Damaged && Away < LandslideReach ? 1 : 0;
		if (Away < NearestWall && Building->GetClassOf() != EBuildingClass::Weak)
		{
			NearestWall = Away;
			Sight.Wall = Footprint.Nearest(Sight.Me.At);
		}
		const FVector2D Near = Footprint.Nearest(Sight.Me.At);
		if (Away > 1.0 && Away < Sight.MyReach.Heavy - 4.0 && Building->GetHealth() <= Blow * 1.05 && KaijuFalls::WouldCover(*Building, Near - Sight.Me.At, Sight.Rival.At + Sight.Rival.Velocity, 4.0))
		{
			Sight.Hammer = Near;
		}
	}
	if (Thoughts % 10 == 0)
	{
		Sight.RunUp = FindRunUp(Sight.Rival.At, Sight.Rival.Yaw);
	}
}

TOptional<FVector2D> AKaijuBotController::FindRunUp(const FVector2D& Rival, double RivalYaw) const
{
	TOptional<FVector2D> Best;
	double BestValue = -1e9;
	const FVector2D Goal = Map.NearestFree(Rival);
	for (int32 I = 0; I < 20; ++I)
	{
		const FVector2D Direction = Way2D(I * 18.0);
		// Hitting him from behind is best, from the side good.
		const double Behind = -(Direction | Way2D(RivalYaw));
		for (const double Far : { 90.0, 125.0, 165.0 })
		{
			const FVector2D Start = Rival + Direction * Far;
			if (!Map.IsFree(Start) || !Map.IsClear(Start, Goal, true))
			{
				break;
			}
			const double Walk = FVector2D::Distance(Start, Sight.Me.At);
			// Not past him: that is where the swings are.
			const FVector2D To = Start - Sight.Me.At;
			const double Along = FMath::Clamp((Rival - Sight.Me.At) | To.GetSafeNormal(), 0.0, Walk);
			const double Passes = FVector2D::Distance(Sight.Me.At + To.GetSafeNormal() * Along, Rival);
			const double Value = Behind * 35.0 + Far * 0.35 - Walk * 0.55 - (Passes < 40.0 ? (40.0 - Passes) * 1.5 : 0.0);
			if (Value > BestValue)
			{
				BestValue = Value;
				Best = Start;
			}
		}
	}
	return Best;
}

void AKaijuBotController::Follow(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival)
{
	Stick = FVector2D::ZeroVector;
	if (!Orders.Goal)
	{
		Way.Reset();
		return;
	}
	const FVector2D Here = Sight.Me.At;
	const FVector2D Goal = *Orders.Goal;
	if (Orders.bStraight || Map.IsClear(Here, Goal, true))
	{
		Way.Reset();
		Stick = (Goal - Here).GetSafeNormal();
	}
	else
	{
		++WayAge;
		if (Way.IsEmpty() || WayAge > WayEvery || FVector2D::Distance(Goal, WayTo) > 25.0)
		{
			Map.FindWay(Here, Goal, Way);
			WayTo = Goal;
			WayAge = 0;
		}
		// A corner is passed a little before it is reached, the more so the faster it goes.
		const double Pass = 8.0 + Sight.Me.Velocity.Size() * 0.25;
		while (Way.Num() > 1 && FVector2D::Distance(Way[0], Here) < Pass)
		{
			Way.RemoveAt(0, 1, EAllowShrinking::No);
		}
		// No way at all: straight on, and whatever is in the way will have to give.
		Stick = ((Way.IsEmpty() ? Goal : Way[0]) - Here).GetSafeNormal();
	}

	// Round the rival, unless the rival is where it is going.
	const FVector2D ToRival = Sight.Rival.At - Here;
	const double Away = ToRival.Size();
	if (Away < 48.0 && Away > 1.0 && FVector2D::Distance(Goal, Sight.Rival.At) > 30.0 && (Stick | ToRival / Away) > 0.5)
	{
		const FVector2D Side(-ToRival.Y, ToRival.X);
		Stick = (Side / Away * ((Stick | Side) >= 0.0 ? 1.0 : -1.0) + Stick * 0.35).GetSafeNormal();
	}
}

void AKaijuBotController::GetFree(const AMonsterCharacter& Mine)
{
	const bool bTries = Orders.Goal.IsSet() && Sight.Me.State == EMonsterState::Free && FVector2D::Distance(*Orders.Goal, Sight.Me.At) > 14.0
		&& (FVector2D::Distance(*Orders.Goal, Sight.Rival.At) > 5.0 || FVector2D::Distance(Sight.Rival.At, Sight.Me.At) > 45.0);
	if (FVector2D::Distance(Sight.Me.At, WasAt) > StuckWithin || !bTries)
	{
		if (bTries)
		{
			Tries = 0;
		}
		WasAt = Sight.Me.At;
		NotMoving = 0.0;
	}
	else
	{
		NotMoving += KaijuBot::ThinkStep;
		LongestStuck = FMath::Max(LongestStuck, NotMoving);
	}

	if (FreeingFor > 0.0)
	{
		FreeingFor -= KaijuBot::ThinkStep;
		Orders.Goal = FreeTo;
		Orders.bStraight = true;
		Orders.bSprint = true;
		return;
	}
	if (NotMoving < StuckAfter + Tries * FreeingTime)
	{
		return;
	}
	// First it hits what is in the way. If that doesn't help, it backs off to one side, and then to the other.
	const FVector2D Ahead = (*Orders.Goal - Sight.Me.At).GetSafeNormal();
	if (Tries % 3 == 0)
	{
		Orders.Hold(EMonsterMove::Heavy);
		FreeTo = Sight.Me.At + Ahead * 40.0;
	}
	else
	{
		FreeTo = Map.NearestFree(Sight.Me.At + Ahead.GetRotated(Tries % 3 == 1 ? 110.0 : -110.0) * 35.0);
	}
	FreeingFor = FreeingTime;
	Way.Reset();
	++Tries;
}

void AKaijuBotController::Push(AMonsterCharacter& Mine, uint8 Buttons)
{
	for (int32 I = 0; I < 7; ++I)
	{
		const uint8 Bit = 1 << I;
		if ((Buttons & Bit) && !(Held & Bit))
		{
			Mine.GetMonsterMovement()->PressMove((EMonsterMove)I);
		}
		else if (!(Buttons & Bit) && (Held & Bit))
		{
			Mine.GetMonsterMovement()->ReleaseMove((EMonsterMove)I);
		}
	}
	Held = Buttons;
}
