#include "Player/KaijuHUD.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Font.h"
#include "EngineUtils.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"

void AKaijuHUD::BeginPlay()
{
	Super::BeginPlay();
	if (UKaijuCombatSubsystem* Combat = GetWorld()->GetSubsystem<UKaijuCombatSubsystem>())
	{
		Combat->OnHit.AddWeakLambda(this, [this](const FKaijuHitEvent& Event)
		{
			const AMonsterCharacter* Victim = Event.Victim.Get();
			if (!Victim)
			{
				return;
			}
			const TCHAR* What = Event.bCrash ? TEXT("crashes")
				: Event.Outcome.Reaction == EHitReaction::Launch ? TEXT("is launched")
				: Event.Outcome.Reaction == EHitReaction::Shove ? TEXT("is shoved")
				: Event.Outcome.Reaction == EHitReaction::Flinch ? TEXT("flinches") : TEXT("holds");
			LastHit = FString::Printf(TEXT("%s %s: %.0f damage"), *Victim->GetData()->DisplayName.ToString(), What, Event.Outcome.Damage);
			const double Speed = Event.Outcome.Velocity.Size();
			if (Speed > 0.0)
			{
				LastHit += FString::Printf(TEXT(", %.0f m/s"), Speed);
			}
		});
	}
}

void AKaijuHUD::Write(const FString& Text, float X, float Y)
{
	const float Scale = Canvas->ClipY / 1080.f;
	const float Size = 1.6f * Scale;
	DrawText(Text, FLinearColor::Black, (X + 2.f) * Scale, (Y + 2.f) * Scale, GEngine->GetMediumFont(), Size);
	DrawText(Text, FLinearColor::White, X * Scale, Y * Scale, GEngine->GetMediumFont(), Size);
}

void AKaijuHUD::DrawHUD()
{
	Super::DrawHUD();
	const AMonsterCharacter* Mine = Cast<AMonsterCharacter>(GetOwningPawn());
	if (!Mine || !Mine->GetData() || !Canvas)
	{
		return;
	}

	const UMonsterMovementComponent& Movement = *Mine->GetMonsterMovement();
	const FMonsterMoveState& State = Movement.GetMoveState();
	const FMonsterMoveStats& Stats = Movement.GetMoveStats();
	FString Text = FString::Printf(TEXT("%s   mass %.0f   %s\n%.0f m/s"), *Mine->GetData()->DisplayName.ToString(), Mine->GetData()->Mass,
		*StaticEnum<EMonsterState>()->GetDisplayNameTextByValue((int64)Movement.GetFight().State).ToString(), Mine->GetVelocity().Size2D() / Kaiju::Metre);
	if (Stats.TopGear() > 0)
	{
		Text += FString::Printf(TEXT("   gear %d of %d   next %.0f%%"), State.Gear, Stats.TopGear(), State.GearFill * 100.0);
	}
	if (Movement.IsOnRubble())
	{
		Text += TEXT("   rubble");
	}
	Write(Text, 40.f, 40.f);

	float Y = 130.f;
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (It->GetData())
		{
			Write(FString::Printf(TEXT("%s   %.0f of %.0f"), *It->GetData()->DisplayName.ToString(), It->GetHealth(), It->GetData()->Health), 40.f, Y);
			Y += 34.f;
		}
	}
	Write(LastHit, 40.f, Y + 10.f);
}
