#include "Effects/KaijuCracks.h"
#include "City/CityData.h"
#include "City/KaijuCitySubsystem.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/DecalComponent.h"
#include "Effects/KaijuEffects.h"
#include "Effects/KaijuEffectsData.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"

namespace
{
	constexpr int32 MostCraters = 14;
	constexpr int32 MostSteps = 14;
	/** Share of a wave's radius in which the street breaks */
	constexpr double WaveShare = 0.25;
	/** Only who is this heavy breaks the street by walking on it. */
	constexpr double HeavyMass = 2.0;
	/** The painted cracks end at this share of the picture. */
	constexpr double Painted = 0.92;
	/** Metres up and down from the street that are painted: kerbs, but not the shins of whoever stands there */
	constexpr double Deep = 0.8;
	/** Seconds in which they run outwards, and in which an old one fades */
	constexpr double GrowTime = 0.16;
	constexpr double FadeTime = 1.6;
	/** Seconds until a body that tips over from standing hits the street */
	constexpr double TipTime = 0.35;
}

bool UKaijuCracks::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId UKaijuCracks::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UKaijuCracks, STATGROUP_Tickables);
}

void UKaijuCracks::OnWorldBeginPlay(UWorld& World)
{
	Super::OnWorldBeginPlay(World);
	Effects = World.GetSubsystem<UKaijuEffects>();
	UKaijuCombatSubsystem* Combat = World.GetSubsystem<UKaijuCombatSubsystem>();
	if (!Effects || !Combat || IsRunningDedicatedServer())
	{
		return;
	}
	Combat->OnWave.AddWeakLambda(this, [this](const FVector& Origin, double Radius) { Break(Origin / Kaiju::Metre, Radius * WaveShare, false); });
	Effects->OnStep.AddWeakLambda(this, [this](const AMonsterCharacter& Monster, const FVector& Step, double Strength)
	{
		if (Monster.GetData()->Mass > HeavyMass)
		{
			Break(Step, 6.0 + 2.0 * Strength, true);
		}
	});
	Effects->OnDown.AddWeakLambda(this, [this](const AMonsterCharacter& Monster, const FVector& At, double Strength)
	{
		const bool bTips = Monster.GetMonsterMovement()->GetFight().State == EMonsterState::Fallen;
		Coming.Add({ At, 9.0 * FMath::Sqrt(1.0 + Monster.GetData()->Mass) * FMath::Max(0.7, Strength), bTips ? TipTime : 0.0 });
	});
}

void UKaijuCracks::Break(const FVector& At, double Radius, bool bStep)
{
	const TArray<TObjectPtr<UMaterialInterface>>& Looks = bStep ? Effects->GetData().Footprints : Effects->GetData().Cracks;
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	FHitResult Street;
	const FVector Top = (At + FVector(0, 0, 2.0)) * Kaiju::Metre;
	if (Looks.IsEmpty() || !GetWorld()->LineTraceSingleByObjectType(Street, Top, Top - FVector(0, 0, 5.0 * Kaiju::Metre), FCollisionObjectQueryParams(ECC_WorldStatic))
		|| (City && Street.ImpactPoint.Z < City->GetData().WaterLevel * Kaiju::Metre))
	{
		return;
	}
	int32 Same = 1;
	for (int32 I = Cracks.Num() - 1; I >= 0; --I)
	{
		// The oldest of its kind makes room.
		Same += Cracks[I].bStep == bStep && !Cracks[I].bGoes ? 1 : 0;
		Cracks[I].bGoes |= Cracks[I].bStep == bStep && Same > (bStep ? MostSteps : MostCraters);
	}

	// Never the same picture twice in a row
	Last = (Last + 1 + Random.RandHelper(FMath::Max(1, Looks.Num() - 1))) % Looks.Num();
	UDecalComponent* Decal = Paint(Looks[Last], FVector(Top.X, Top.Y, Street.ImpactPoint.Z), Radius, Random.FRandRange(0.f, 360.f));
	Decal->SetSortOrder(++Made);
	if (!bStep)
	{
		Decal->SetFadeScreenSize(0.f);
	}
	FCrack& One = Cracks.AddDefaulted_GetRef();
	One.Decal = Decal;
	One.Paint = Decal->CreateDynamicMaterialInstance();
	One.Paint->SetScalarParameterValue(TEXT("Grown"), 0.f);
	One.bStep = bStep;
}

UDecalComponent* UKaijuCracks::Paint(UMaterialInterface* Look, const FVector& At, double Radius, double Yaw)
{
	AActor* Actor = GetWorld()->SpawnActor<AActor>();
	UDecalComponent* Decal = NewObject<UDecalComponent>(Actor);
	Actor->SetRootComponent(Decal);
	Decal->SetDecalMaterial(Look);
	Decal->DecalSize = FVector(Deep, Radius / Painted, Radius / Painted) * Kaiju::Metre;
	Decal->SetWorldLocationAndRotation(At, FRotator(-90.0, Yaw, 0.0));
	Decal->RegisterComponent();
	return Decal;
}

void UKaijuCracks::WarmUp(double Dt)
{
	const APlayerController* Player = GetWorld()->GetFirstPlayerController();
	if (!Player || !Effects || Effects->GetData().Cracks.IsEmpty())
	{
		return;
	}
	FVector Eye;
	FRotator Way;
	Player->GetPlayerViewPoint(Eye, Way);
	if (!First.IsValid())
	{
		First = Paint(Effects->GetData().Cracks[0], Eye, 0.01, 0.0);
		First->DecalSize = FVector(1.0);
		First->SetFadeScreenSize(0.f);
	}
	First->SetWorldLocation(Eye + Way.Vector() * Kaiju::Metre);
	WarmTime -= Dt;
	if (WarmTime <= 0.0)
	{
		First->GetOwner()->Destroy();
	}
}

void UKaijuCracks::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (WarmTime > 0.0)
	{
		WarmUp(DeltaTime);
	}
	for (int32 I = Coming.Num() - 1; I >= 0; --I)
	{
		Coming[I].In -= DeltaTime;
		if (Coming[I].In <= 0.0)
		{
			Break(Coming[I].At, Coming[I].Radius, false);
			Coming.RemoveAt(I);
		}
	}
	for (int32 I = Cracks.Num() - 1; I >= 0; --I)
	{
		FCrack& One = Cracks[I];
		if (One.Age < GrowTime && One.Paint.IsValid())
		{
			One.Age += DeltaTime;
			One.Paint->SetScalarParameterValue(TEXT("Grown"), FMath::Sqrt(FMath::Min(1.0, One.Age / GrowTime)));
		}
		if (One.bGoes)
		{
			One.Left -= DeltaTime / FadeTime;
			if (One.Paint.IsValid())
			{
				One.Paint->SetScalarParameterValue(TEXT("Strength"), FMath::SmoothStep(0.0, 1.0, One.Left));
			}
		}
		if (One.Left <= 0.0)
		{
			if (One.Decal.IsValid())
			{
				One.Decal->GetOwner()->Destroy();
			}
			Cracks.RemoveAt(I);
		}
	}
}
