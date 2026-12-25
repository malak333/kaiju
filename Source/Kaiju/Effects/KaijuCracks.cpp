#include "Effects/KaijuCracks.h"
#include "City/CityData.h"
#include "City/KaijuCitySubsystem.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Components/DecalComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Effects/KaijuEffects.h"
#include "Effects/KaijuEffectsData.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Rules/LyingRules.h"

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
	/** Within this share of it slabs stand up. */
	constexpr double SlabShare = 0.5;
	/** Who falls down presses most of them flat. */
	constexpr double FlatHigh = 0.45;
	/** Metres up and down from the street that are painted: kerbs, but not the shins of whoever stands there */
	constexpr double Deep = 0.8;
	/** Seconds in which they run outwards, and in which an old one fades */
	constexpr double GrowTime = 0.16;
	constexpr double FadeTime = 1.6;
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
	for (const UMaterialInterface* Look : Effects->GetData().Cracks)
	{
		const FString Name = Look ? Look->GetPathName().Replace(TEXT("MI_"), TEXT("SM_")) : FString();
		Slabs.Add(LoadObject<UStaticMesh>(nullptr, *Name, nullptr, LOAD_NoWarn | LOAD_Quiet));
	}
	Combat->OnWave.AddWeakLambda(this, [this](const FVector& Origin, double Radius) { Break(Origin / Kaiju::Metre, Radius * WaveShare, 1.0, false); });
	Effects->OnStep.AddWeakLambda(this, [this](const AMonsterCharacter& Monster, const FVector& Step, double Strength)
	{
		if (Monster.GetData()->Mass > HeavyMass)
		{
			Break(Step, 6.0 + 2.0 * Strength, 0.0, true);
		}
	});
	Effects->OnDown.AddWeakLambda(this, [this](const AMonsterCharacter& Monster, const FVector& At, double Strength)
	{
		// Wide enough to be seen around whoever lies on it
		Break(At, FBox(Monster.GetLying().Trunk).GetExtent().Size2D() * FMath::Lerp(0.6, 1.0, Strength), FlatHigh, false);
	});
}

void UKaijuCracks::Break(const FVector& At, double Radius, double High, bool bStep)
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
	const FVector Middle(Top.X, Top.Y, Street.ImpactPoint.Z);
	const double Yaw = Random.FRandRange(0.f, 360.f);
	UDecalComponent* Decal = Paint(Looks[Last], Middle, Radius, Yaw);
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
	One.High = High;
	if (High > 0.0 && Slabs.IsValidIndex(Last) && Slabs[Last])
	{
		One.Slabs = StandUp(Slabs[Last], *Decal, Middle, Radius, Yaw);
	}
}

UStaticMeshComponent* UKaijuCracks::StandUp(UStaticMesh* Mesh, UDecalComponent& Decal, const FVector& At, double Radius, double Yaw)
{
	// At the edge of a quay some would hang over the water.
	for (int32 I = 0; I < 8; ++I)
	{
		const FVector There = At + FRotator(0.0, I * 45.0, 0.0).Vector() * Radius * SlabShare * Kaiju::Metre;
		if (!GetWorld()->LineTraceTestByObjectType(There + FVector(0, 0, Kaiju::Metre), There - FVector(0, 0, Kaiju::Metre), FCollisionObjectQueryParams(ECC_WorldStatic)))
		{
			return nullptr;
		}
	}
	UStaticMeshComponent* Pieces = NewObject<UStaticMeshComponent>(Decal.GetOwner());
	Pieces->SetStaticMesh(Mesh);
	Pieces->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Pieces->SetReceivesDecals(false);
	Pieces->bAffectDistanceFieldLighting = false;
	Pieces->SetWorldTransform(FTransform(FRotator(0.0, Yaw, 0.0), At, FVector(Radius / Painted, Radius / Painted, 0.01)));
	Pieces->RegisterComponent();
	return Pieces;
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
	for (int32 I = Cracks.Num() - 1; I >= 0; --I)
	{
		FCrack& One = Cracks[I];
		const bool bMoves = One.Age < GrowTime || One.bGoes;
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
		if (bMoves && One.Slabs.IsValid())
		{
			FVector Scale = One.Slabs->GetComponentScale();
			Scale.Z = FMath::Max(0.01, Scale.X * One.High * FMath::Sqrt(FMath::Min(1.0, One.Age / GrowTime)) * FMath::SmoothStep(0.0, 1.0, One.Left));
			One.Slabs->SetWorldScale3D(Scale);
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
