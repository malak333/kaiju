#include "Match/KaijuMatchSubsystem.h"
#include "Camera/CameraTypes.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Engine/World.h"
#include "GameFramework/WorldSettings.h"
#include "Kaiju.h"
#include "KaijuUnits.h"
#include "Kismet/GameplayStatics.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterMovementComponent.h"
#include "Sound/SoundBase.h"

namespace
{
	/** A building within this of a falling one was most likely knocked over by it. Metres. */
	constexpr double Touching = 12.0;
	/** The last seconds of the intro are counted down. */
	constexpr double CountFrom = 3.0;

	FVector2D Place(const AMonsterCharacter& Monster) { return FVector2D(Monster.GetActorLocation()) / Kaiju::Metre; }
}

void UKaijuMatchSubsystem::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Data = UKaijuMatchData::Load(this);
	if (UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>())
	{
		City->OnNews.AddUObject(this, &UKaijuMatchSubsystem::Hear);
	}
}

TStatId UKaijuMatchSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuMatchSubsystem, STATGROUP_Tickables);
}

void UKaijuMatchSubsystem::SetMonster(EMonsterKind Kind, AMonsterCharacter* Monster)
{
	Sides[(int32)Kind].Monster = Monster;
}

AMonsterCharacter* UKaijuMatchSubsystem::RivalOf(const AMonsterCharacter* Monster) const
{
	return Sides[Sides[0].Monster == Monster ? 1 : 0].Monster.Get();
}

void UKaijuMatchSubsystem::Halt(bool bHalted)
{
	for (const FSide& Side : Sides)
	{
		if (AMonsterCharacter* Monster = Side.Monster.Get())
		{
			Monster->GetMonsterMovement()->SetHalted(bHalted);
		}
	}
}

void UKaijuMatchSubsystem::Show(EMatchView View)
{
	const AMonsterCharacter* Monsters[2] = { Sides[0].Monster.Get(), Sides[1].Monster.Get() };
	Shots.Start(*GetWorld(), View, Monsters, Match.Winner);
}

bool UKaijuMatchSubsystem::IsOwnView() const
{
	FMinimalViewInfo Where;
	double Fade;
	return !Shots.Look(Where, Fade);
}

float UKaijuMatchSubsystem::GetFade() const
{
	FMinimalViewInfo Where;
	double Fade;
	Shots.Look(Where, Fade);
	return Fade;
}

void UKaijuMatchSubsystem::Begin()
{
	if (!Sides[0].Monster.IsValid() || !Sides[1].Monster.IsValid())
	{
		UE_LOG(LogKaiju, Error, TEXT("No match without two monsters"));
		return;
	}
	Down.Reset();
	SetSlow(false);
	CountedTo = CountFrom + 1.0;
	for (FSide& Side : Sides)
	{
		Side.Tally = FMatchTally();
		Side.LastHealth = Side.Monster->GetHealth();
		Side.bFlying = false;
	}
	Match.Begin(Data->Rules, News);
	for (const FMatchNews& One : News)
	{
		Carry(One);
	}
	News.Reset();
}

void UKaijuMatchSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	Shots.Advance(DeltaTime / FMath::Max(0.01f, GetWorld()->GetWorldSettings()->TimeDilation));
	if (Match.Phase == EMatchPhase::Waiting || !Sides[0].Monster.IsValid() || !Sides[1].Monster.IsValid())
	{
		return;
	}
	for (int32 I = 0; I < 2; ++I)
	{
		Watch(I);
	}

	// What comes after the last blow is a show for the players, so it runs on their time.
	const double Own = DeltaTime / FMath::Max(0.01f, GetWorld()->GetWorldSettings()->TimeDilation);
	const bool Empty[2] = { Sides[0].Monster->GetHealth() <= 0.0, Sides[1].Monster->GetHealth() <= 0.0 };
	Match.Advance(Data->Rules, Empty, Match.Phase == EMatchPhase::Over ? Own : DeltaTime, News);
	for (const FMatchNews& One : News)
	{
		Carry(One);
	}
	News.Reset();

	if (Match.Phase == EMatchPhase::Intro)
	{
		const double ToGo = FMath::CeilToDouble(Data->Rules.IntroTime - Match.Time);
		if (ToGo < CountedTo && ToGo <= CountFrom)
		{
			CountedTo = ToGo;
			Play(Data->Count);
		}
	}
	if (SlowLeft > 0.0 && (SlowLeft -= Own) <= 0.0)
	{
		SetSlow(false);
	}
}

void UKaijuMatchSubsystem::Watch(int32 I)
{
	FSide& Side = Sides[I];
	FSide& Rival = Sides[1 - I];
	const AMonsterCharacter& Monster = *Side.Monster;

	// Read from the health itself, so nothing that ever hurts a monster is forgotten.
	const double Lost = Side.LastHealth - Monster.GetHealth();
	Side.LastHealth = Monster.GetHealth();
	if (Lost > 0.0 && Match.Phase == EMatchPhase::Fight)
	{
		Match.Fighters[I].Suffered += Lost / Monster.GetData()->Health;
		Rival.Tally.DamageDealt += Lost;
		const FMonsterFight& Dealt = Rival.Monster->GetMonsterMovement()->GetFight();
		UE_LOG(LogKaiju, Verbose, TEXT("%s loses %.0f: rival's move %d, state %d, own state %d"), *Monster.GetName(), Lost, (int32)Dealt.Move, (int32)Dealt.State, (int32)Monster.GetMonsterMovement()->GetFight().State);
	}

	const FMonsterFight& Fight = Monster.GetMonsterMovement()->GetFight();
	const bool bFlying = Fight.State == EMonsterState::Launched;
	if (bFlying && !Side.bFlying)
	{
		Side.ThrownFrom = Place(Monster);
	}
	if (bFlying)
	{
		Rival.Tally.LongestThrow = FMath::Max(Rival.Tally.LongestThrow, FVector2D::Distance(Side.ThrownFrom, Place(Monster)));
	}
	Side.bFlying = bFlying;
	Match.Fighters[I].bThrown = bFlying;
}

void UKaijuMatchSubsystem::Carry(const FMatchNews& One)
{
	AMonsterCharacter* Who = One.Who == INDEX_NONE ? nullptr : Sides[One.Who].Monster.Get();
	AMonsterCharacter* Rival = One.Who == INDEX_NONE ? nullptr : Sides[1 - One.Who].Monster.Get();
	switch (One.What)
	{
	case EMatchEvent::IntroStarts:
		Halt(true);
		Show(EMatchView::Intro);
		break;
	case EMatchEvent::FightStarts:
		Halt(false);
		Show(EMatchView::Own);
		Play(Data->Fight);
		break;
	case EMatchEvent::StormWarning:
		Play(Data->Thunder);
		break;
	case EMatchEvent::FinalFall:
		Play(Data->Bell);
		Play(Data->Thunder, 0.8f);
		break;
	case EMatchEvent::Falls:
		Who->Fall();
		Play(Data->Falls);
		break;
	case EMatchEvent::Rises:
		Who->Rise(One.HealthShare);
		Rival->SetUltimate(1.0);
		// The gift isn't damage.
		Sides[One.Who].LastHealth = Who->GetHealth();
		break;
	case EMatchEvent::KnockedOut:
		Who->Fall();
		SetSlow(true);
		Play(Data->KnockedOut);
		break;
	case EMatchEvent::Decided:
		// Nobody stops pressing buttons at this very moment, and the winner doesn't leap away over the roofs or bite whoever lies there.
		for (const FSide& Side : Sides)
		{
			if (AMonsterCharacter* Monster = Side.Monster.Get())
			{
				Monster->GetMonsterMovement()->Finish();
			}
		}
		Show(EMatchView::Knockout);
		break;
	case EMatchEvent::ResultShown:
		Halt(true);
		Show(EMatchView::Result);
		break;
	}
	OnMatchEvent.Broadcast(One.What, Who);
}

void UKaijuMatchSubsystem::Hear(const FCityEvent& Event)
{
	const ADestructibleBuilding* Building = Event.Building.Get();
	const bool bFalls = Event.What == ECityNews::Groans || Event.What == ECityNews::Topples || Event.What == ECityNews::Flattened;
	if (!Building || !bFalls || Match.Phase != EMatchPhase::Fight || Down.Contains(Building))
	{
		return;
	}
	const int32 Culprit = CulpritOf(*Building);
	Down.Add(Building, Culprit);
	if (Culprit != INDEX_NONE)
	{
		++Sides[Culprit].Tally.Buildings;
	}
}

int32 UKaijuMatchSubsystem::CulpritOf(const ADestructibleBuilding& Building) const
{
	const FFootprint& Footprint = Building.GetFootprint();
	int32 Culprit = INDEX_NONE;
	double Nearest = TNumericLimits<double>::Max();
	for (int32 I = 0; I < 2; ++I)
	{
		if (const AMonsterCharacter* Monster = Sides[I].Monster.Get())
		{
			const double Away = Footprint.Distance(Place(*Monster)) - Monster->GetData()->Radius;
			if (Away < Nearest)
			{
				Nearest = Away;
				Culprit = Sides[I].bFlying ? 1 - I : I;
			}
		}
	}
	for (const TPair<TWeakObjectPtr<const ADestructibleBuilding>, int32>& One : Down)
	{
		const ADestructibleBuilding* Other = One.Key.Get();
		if (!Other || Other == &Building || Other->GetState() != EBuildingState::Falling)
		{
			continue;
		}
		const FFallingPiece& Piece = Other->GetPiece();
		const double Ahead = Piece.AheadTo(Footprint);
		if (Ahead >= 0.0 && Nearest > Touching)
		{
			return One.Value;
		}
	}
	return Culprit;
}

void UKaijuMatchSubsystem::SetSlow(bool bSlow)
{
	SlowLeft = bSlow ? Data->Rules.SlowTime : 0.0;
	UGameplayStatics::SetGlobalTimeDilation(this, bSlow ? Data->Rules.SlowSpeed : 1.f);
}

void UKaijuMatchSubsystem::Play(USoundBase* Sound, float Volume) const
{
	if (Sound)
	{
		UGameplayStatics::PlaySound2D(this, Sound, Volume);
	}
}
