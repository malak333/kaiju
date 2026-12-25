#include "City/KaijuCitySubsystem.h"
#include "City/BuildingData.h"
#include "City/CityData.h"
#include "City/DestructibleBuilding.h"
#include "City/MooredShip.h"
#include "City/RubblePile.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Kaiju.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInterface.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/HitRules.h"

namespace
{
	/** A monster is touched when the falling front gets down to this share of its height. */
	constexpr double HeadHeight = 0.8;
	/** Blows reach walls a little further than bodies: a wall is wide. */
	constexpr double WallReach = 4.0;
	/** Piles closer than this would be one pile. Metres. */
	constexpr double PilesApart = 15.0;

	FVector2D FlatFeet(const AMonsterCharacter& Monster) { return FVector2D(Monster.GetFeet()) / Kaiju::Metre; }
}

TStatId UKaijuCitySubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuCitySubsystem, STATGROUP_Tickables);
}

void UKaijuCitySubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	Data = LoadObject<UCityData>(nullptr, TEXT("/Game/City/DA_City.DA_City"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	if (!Data)
	{
		Data = NewObject<UCityData>(this);
	}
}

void UKaijuCitySubsystem::Join(ADestructibleBuilding& Building)
{
	Building.Id = Buildings.Add(&Building);
	Building.Health = ToughnessOf(Building).Health;
}

const FBuildingToughness& UKaijuCitySubsystem::ToughnessOf(const ADestructibleBuilding& Building) const
{
	return Data->Toughness(Building.GetClassOf());
}

void UKaijuCitySubsystem::Tell(ECityNews What, const ADestructibleBuilding& Building, const FVector& Place, const FVector2D& Direction, double Strength)
{
	FCityEvent Event;
	Event.What = What;
	Event.Building = &Building;
	Event.Place = Place;
	Event.Direction = Direction;
	Event.Strength = Strength;
	static const TCHAR* Words[] = { TEXT("is struck"), TEXT("is damaged"), TEXT("groans"), TEXT("topples"), TEXT("knocks another over"), TEXT("is held"), TEXT("breaks"), TEXT("lands"), TEXT("is flattened"), TEXT("feeds Golem") };
	UE_LOG(LogKaiju, Verbose, TEXT("%s (%d) %s at %.0f, %.0f, lean %.0f"), *Building.GetActorNameOrLabel(), Building.Id, Words[(int32)What], Place.X, Place.Y, FMath::RadiansToDegrees(Building.Fall.Angle));
	OnNews.Broadcast(Event);
}

void UKaijuCitySubsystem::Hit(ADestructibleBuilding& Building, const FBuildingHit& Blow, bool bRuin, AMonsterCharacter* Spared)
{
	if (!Building.IsSolid() || Building.State == EBuildingState::Falling)
	{
		return;
	}
	const FBuildingToughness& Toughness = ToughnessOf(Building);
	const FVector2D Face = Building.Footprint.Center - Blow.Direction * Building.Footprint.EdgeAlong(Blow.Direction);
	Building.Health = bRuin ? 0.0 : FMath::Max(0.0, Building.Health - Blow.Damage);
	Tell(ECityNews::Struck, Building, FVector(Face, Building.GetGround() + FMath::Min(Blow.Height, Building.GetHeight())), Blow.Direction, Blow.Damage);

	switch (Building.State)
	{
	case EBuildingState::Leaning:
		// Any further blow is enough to bring it, and what holds it, down.
		Resume(Building);
		break;
	case EBuildingState::Rubble:
		if (Building.Health <= 0.0)
		{
			Building.bStump = false;
			FRandomStream Random(Building.Id * 7919 + 13);
			LeavePile(Building.Footprint.Center, Building.GetGround(), 1.3, Random);
			Building.Show();
			Tell(ECityNews::Flattened, Building, FVector(Building.Footprint.Center, Building.GetGround()), Blow.Direction);
		}
		break;
	default:
		if (Building.Health <= 0.0)
		{
			StartFall(Building, Blow, 1);
			if (Spared)
			{
				Building.Met.Add(Spared);
			}
		}
		else if (Building.State == EBuildingState::Intact && Building.Health <= Toughness.Health * Toughness.DamagedBelow)
		{
			Building.State = EBuildingState::Damaged;
			Building.Windows = 0.7;
			Building.Show();
			Tell(ECityNews::Damaged, Building, FVector(Building.Footprint.Center, Building.GetGround() + Building.GetHeight() * 0.5), Blow.Direction);
		}
		break;
	}
}

void UKaijuCitySubsystem::StartFall(ADestructibleBuilding& Building, const FBuildingHit& Blow, int32 Chain)
{
	Building.State = EBuildingState::Falling;
	Building.Health = 0.0;
	Building.Chain = Chain;
	Building.Windows = 1.0;
	Building.Met.Reset();
	Building.Fall = FBuildingFall();
	Building.Fall.Direction = KaijuRules::WayOf(Blow.Direction);
	Building.Fall.StartSpeed = KaijuRules::FallStartSpeed(Data->Fall, Blow, Building.GetHeight());
	Building.Fall.Height = Building.GetHeight();
	Building.Fall.WarnTime = Chain > 1 ? Data->Fall.WarnTimeInChain : Data->Fall.WarnTime;
	Building.Piece = KaijuRules::MakePiece(Building.Footprint, Building.Fall.Direction, Building.GetHeight(), Building.GetCut());
	Building.Show();
	Tell(ECityNews::Groans, Building, FVector(Building.Piece.Hinge, Building.GetGround()), Building.Fall.Direction);
}

void UKaijuCitySubsystem::Resume(ADestructibleBuilding& Building)
{
	ADestructibleBuilding* Holder = Building.HeldBy.Get();
	Building.HeldBy.Reset();
	Building.State = EBuildingState::Falling;
	Building.Fall.Speed = FMath::Max(Building.Fall.StartSpeed, 0.1);
	Tell(ECityNews::Topples, Building, FVector(Building.Piece.Hinge, Building.GetGround()), Building.Fall.Direction);
	if (Holder && Holder->IsStanding())
	{
		FBuildingHit Push;
		Push.Direction = Building.Fall.Direction;
		Push.Push = 20.0;
		Push.Height = Holder->GetHeight();
		StartFall(*Holder, Push, Building.Chain + 1);
	}
}

void UKaijuCitySubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	// A long hitch must not turn into a longer one.
	Left = FMath::Min(Left + DeltaTime, 0.25);
	for (; Left >= FBuildingFall::Step; Left -= FBuildingFall::Step)
	{
		Step();
	}
	for (ADestructibleBuilding* Building : Buildings)
	{
		if (Building && Building->State == EBuildingState::Falling)
		{
			Building->ShowFall();
		}
	}
}

void UKaijuCitySubsystem::Step()
{
	// By number, not by who was hit first, so it ends the same on every machine.
	for (int32 I = 0; I < Buildings.Num(); ++I)
	{
		ADestructibleBuilding* Building = Buildings[I];
		if (!Building)
		{
			continue;
		}
		if (Building->State == EBuildingState::Leaning && (!Building->HeldBy.IsValid() || !Building->HeldBy->IsStanding()))
		{
			Resume(*Building);
		}
		if (Building->State != EBuildingState::Falling)
		{
			continue;
		}

		const bool bWasWarning = Building->Fall.IsWarning();
		Building->Fall.Advance(Data->Fall);
		if (Building->Fall.IsWarning())
		{
			continue;
		}
		if (bWasWarning)
		{
			Tell(ECityNews::Topples, *Building, FVector(Building->Piece.Hinge, Building->GetGround()), Building->Fall.Direction);
		}
		CrushUnder(*Building, false);

		while (Building->State == EBuildingState::Falling)
		{
			ADestructibleBuilding* First = nullptr;
			double FirstAt = Building->Fall.Angle;
			for (ADestructibleBuilding* Other : Buildings)
			{
				if (!Other || Other == Building || !(Other->IsStanding() || Other->State == EBuildingState::Leaning) || Building->Met.Contains(Other))
				{
					continue;
				}
				const double Ahead = Building->Piece.AheadTo(Other->Footprint);
				const double At = Ahead < 0.0 ? -1.0 : Building->Piece.AngleAtContact(Ahead, Other->GetHeight() + Other->GetGround() - Building->GetGround());
				if (At >= 0.0 && At <= FirstAt)
				{
					First = Other;
					FirstAt = At;
				}
			}
			if (!First || !Meet(*Building, *First))
			{
				break;
			}
		}
		if (Building->State == EBuildingState::Falling && Building->Fall.Angle >= Building->Piece.LandingAngle())
		{
			Building->Fall.Angle = Building->Piece.LandingAngle();
			CrushUnder(*Building, true);
			ComeDown(*Building, Building->Piece.Reach());
		}
	}
}

bool UKaijuCitySubsystem::Meet(ADestructibleBuilding& Falling, ADestructibleBuilding& Standing)
{
	Falling.Met.Add(&Standing);
	const FVector2D Way = Falling.Fall.Direction;
	const double Ahead = FMath::Max(0.0, Falling.Piece.AheadTo(Standing.Footprint));
	const double Ground = Falling.GetGround();
	const FVector Contact(Falling.Piece.Hinge + Way * Ahead, Ground + FMath::Min(Standing.GetHeight(), Falling.GetCut() + Falling.Piece.Length * FMath::Cos(Falling.Fall.Angle)));
	if (Standing.State == EBuildingState::Leaning)
	{
		Resume(Standing);
		return true;
	}

	const EBuildingClass Mine = Falling.GetClassOf();
	const EBuildingClass Theirs = Standing.GetClassOf();
	const FBuildingToughness& Toughness = ToughnessOf(Standing);
	FBuildingHit Push;
	Push.Direction = Way;
	Push.Damage = Toughness.Health * (Mine > Theirs ? 1.0 : Mine == Theirs ? Data->Fall.DamageFromEqual : Data->Fall.DamageFromWeaker);
	Push.Push = Falling.Fall.Speed * Falling.Piece.Length;
	Push.Height = Contact.Z - Ground;
	const EFallMeeting Meeting = KaijuRules::MeetBuilding(Mine, Theirs, Standing.Health > Push.Damage, Falling.Chain, Data->Fall.LongestChain);
	switch (Meeting)
	{
	case EFallMeeting::KnocksOver:
		StartFall(Standing, Push, Falling.Chain + 1);
		Falling.Fall.Speed *= Data->Fall.KeptInChain;
		Tell(ECityNews::KnocksOver, Falling, Contact, Way);
		return true;
	case EFallMeeting::Held:
		Hit(Standing, Push);
		Falling.State = EBuildingState::Leaning;
		Falling.HeldBy = &Standing;
		Falling.ShowFall();
		Tell(ECityNews::Held, Falling, Contact, Way);
		return false;
	default:
		// At the end of a chain it breaks against a building it could otherwise have felled.
		Push.Damage = FMath::Min(Push.Damage, FMath::Max(0.0, Standing.Health - 1.0));
		Hit(Standing, Push);
		CrushUnder(Falling, true);
		ComeDown(Falling, Ahead);
		return false;
	}
}

void UKaijuCitySubsystem::CrushUnder(ADestructibleBuilding& Falling, bool bEverythingBelow)
{
	UKaijuCombatSubsystem* Combat = GetWorld()->GetSubsystem<UKaijuCombatSubsystem>();
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It && Combat; ++It)
	{
		if (!It->GetData() || Falling.Met.Contains(*It))
		{
			continue;
		}
		const double Radius = It->GetData()->Radius;
		const FVector2D At = Falling.Piece.AheadAndAside(FlatFeet(**It));
		const double Ground = Falling.GetGround();
		if (At.X < -Radius * 0.5 || FMath::Abs(At.Y) > Falling.Piece.HalfWidth + Radius * 0.5)
		{
			continue;
		}
		const double Head = It->GetFeet().Z / Kaiju::Metre - Ground + It->GetData()->Height * HeadHeight;
		const double Touches = Falling.Piece.AngleAtContact(FMath::Max(0.0, At.X - Radius * 0.5), Head);
		const bool bUnder = bEverythingBelow && At.X < Falling.Piece.Length * FMath::Sin(FMath::Min(Falling.Fall.Angle, UE_DOUBLE_HALF_PI)) + Radius * 0.5;
		if (bUnder || (Touches >= 0.0 && Falling.Fall.Angle >= Touches))
		{
			Falling.Met.Add(*It);
			Combat->Crush(**It, ToughnessOf(Falling).CrushDamage, Falling.Fall.Direction);
		}
	}
}

void UKaijuCitySubsystem::ComeDown(ADestructibleBuilding& Building, double Ahead)
{
	const bool bLanded = Ahead >= Building.Piece.Reach();
	const FVector2D Way = Building.Fall.Direction;
	const double Ground = Building.GetGround();
	Tell(bLanded ? ECityNews::Lands : ECityNews::Breaks, Building, FVector(Building.Piece.Hinge + Way * Ahead * 0.5, Ground), Way);

	const EBuildingClass Class = Building.GetClassOf();
	Building.State = EBuildingState::Rubble;
	Building.bStump = Class != EBuildingClass::Weak;
	Building.Health = ToughnessOf(Building).Health * Data->StumpHealth;
	Building.Show();

	FRandomStream Random(Building.Id * 7919 + 1);
	const double Scale = Class == EBuildingClass::Weak ? 0.85 : Class == EBuildingClass::Medium ? 1.1 : 1.4;
	if (!Building.bStump)
	{
		LeavePile(Building.Footprint.Center, Ground, 1.15, Random);
	}
	const int32 Count = FMath::Clamp(FMath::RoundToInt(Ahead / Data->PileEvery), 1, Data->MostPiles);
	for (int32 I = 0; I < Count; ++I)
	{
		const double Out = Ahead * (I + 0.5) / Count;
		const double Side = Building.Piece.HalfWidth * Random.FRandRange(-0.4f, 0.4f);
		LeavePile(Building.Piece.Hinge + Way * Out + FVector2D(-Way.Y, Way.X) * Side, Ground, Scale * Random.FRandRange(0.85f, 1.15f), Random);
	}
}

void UKaijuCitySubsystem::LeavePile(const FVector2D& Where, double Ground, double Scale, FRandomStream& Random)
{
	const int32 Pick = Data->RubbleMeshes.IsEmpty() ? INDEX_NONE : Random.RandHelper(Data->RubbleMeshes.Num());
	const double Yaw = Random.FRandRange(0.f, 360.f);
	for (const ADestructibleBuilding* Building : Buildings)
	{
		if (Building && Building->IsSolid() && Building->Footprint.Distance(Where) < 8.0 * Scale)
		{
			return;
		}
	}
	for (const ARubblePile* Pile : Piles)
	{
		if (Pile && FVector2D::Distance(FVector2D(Pile->GetActorLocation()) / Kaiju::Metre, Where) < PilesApart)
		{
			return;
		}
	}
	ARubblePile* Pile = ARubblePile::Spawn(*GetWorld(), Pick == INDEX_NONE ? nullptr : Data->RubbleMeshes[Pick].Get(), FVector(Where, Ground) * Kaiju::Metre, Yaw, Scale);
	Piles.Add(Pile);

	// Whoever stands there now stands on it, not in it.
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (It->GetData() && FVector2D::Distance(FlatFeet(**It), Where) < Pile->GetSize().X * 0.5 + It->GetData()->Radius)
		{
			It->StandOn(*Pile);
		}
	}
}

void UKaijuCitySubsystem::StrikeBuildings(AMonsterCharacter& Attacker, const FMonsterStrike& Strike, double Speed)
{
	UMonsterMovementComponent& Movement = *Attacker.GetMonsterMovement();
	const FVector2D From = FlatFeet(Attacker);
	const double Facing = Movement.GetMoveState().Yaw;
	const FVector2D Forward(FRotator(0.0, Facing, 0.0).Vector());
	const double Arc = Strike.bAllAround ? 180.0 : FMath::Min(Strike.HalfArc, Data->StrikeArc);
	const double Mass = Attacker.GetData()->Mass;
	const double Low = Attacker.GetFeet().Z / Kaiju::Metre;
	const double Push = KaijuRules::LaunchSpeed(FMath::Max(Speed, (double)Data->LightPush), Mass, 1.0);
	const auto Reaches = [&](const FVector2D& Nearest, uint32 Id)
	{
		const FVector2D To = Nearest - From;
		const double Off = To.IsNearlyZero(1.0) ? 0.0 : FMath::Abs(FMath::FindDeltaAngleDegrees(Facing, FMath::RadiansToDegrees(FMath::Atan2(To.Y, To.X))));
		return To.Size() <= Strike.Reach + WallReach && Off <= Arc && Movement.MarkStruck(Id);
	};
	for (TActorIterator<AMooredShip> It(GetWorld()); It; ++It)
	{
		if (Reaches(It->Nearest(From), It->GetUniqueID()))
		{
			It->Strike(FVector(From, Low + Attacker.GetData()->Height * 0.4), KaijuRules::WayOf((It->Nearest(From) - From).GetSafeNormal() + Forward), Push);
		}
	}
	for (int32 I = 0; I < Buildings.Num(); ++I)
	{
		ADestructibleBuilding* Building = Buildings[I];
		if (!Building || !Building->IsSolid() || Building->State == EBuildingState::Falling)
		{
			continue;
		}
		if (!Reaches(Building->Footprint.Nearest(From), Building->GetUniqueID()))
		{
			continue;
		}
		FBuildingHit Blow;
		Blow.Direction = KaijuRules::WayOf((Building->Footprint.Center - From).GetSafeNormal() + Forward * (Strike.bAllAround ? 0.0 : 1.5));
		Blow.Damage = Strike.DamageAt(FMath::Max(Movement.GetFight().RunGear, Movement.GetMoveState().Gear));
		Blow.Push = Push;
		Blow.Height = FMath::Max(0.0, Low - Building->GetGround()) + Attacker.GetData()->Height * 0.6;
		Hit(*Building, Blow);
	}
}

int32 UKaijuCitySubsystem::ToppleDamaged(const FVector2D& From, double Within, double Push)
{
	int32 Count = 0;
	for (int32 I = 0; I < Buildings.Num(); ++I)
	{
		ADestructibleBuilding* Building = Buildings[I];
		if (!Building || Building->Footprint.Distance(From) > Within || (Building->State != EBuildingState::Damaged && Building->State != EBuildingState::Leaning))
		{
			continue;
		}
		FBuildingHit Blow;
		Blow.Direction = KaijuRules::WayOf(Building->Footprint.Center - From);
		Blow.Push = Push;
		Blow.Height = Building->GetHeight() * 0.3;
		Hit(*Building, Blow, true);
		++Count;
	}
	return Count;
}

ARubblePile* UKaijuCitySubsystem::NearestPile(const FVector2D& To, double Within) const
{
	ARubblePile* Best = nullptr;
	for (ARubblePile* Pile : Piles)
	{
		const double Distance = Pile ? FVector2D::Distance(FVector2D(Pile->GetActorLocation()) / Kaiju::Metre, To) : Within;
		if (Distance < Within)
		{
			Best = Pile;
			Within = Distance;
		}
	}
	return Best;
}

void UKaijuCitySubsystem::UsePile(ARubblePile& Pile)
{
	FCityEvent Event;
	Event.What = ECityNews::RubbleUsed;
	Event.Place = Pile.GetActorLocation() / Kaiju::Metre;
	OnNews.Broadcast(Event);
	Piles.Remove(&Pile);
	Pile.Destroy();
}

UMaterialInterface* UKaijuCitySubsystem::SeeThrough(UMaterialInterface* Plain)
{
	if (!Plain)
	{
		return nullptr;
	}
	if (const TObjectPtr<UMaterialInterface>* Known = Faded.Find(Plain))
	{
		return *Known;
	}
	const FString Name = Plain->GetName() + TEXT("_Fade");
	UMaterialInterface* Twin = LoadObject<UMaterialInterface>(nullptr, *(FPackageName::GetLongPackagePath(Plain->GetPackage()->GetName()) / Name + TEXT(".") + Name), nullptr, LOAD_NoWarn | LOAD_Quiet);
	Faded.Add(Plain, Twin ? Twin : Plain);
	return Twin ? Twin : Plain;
}
