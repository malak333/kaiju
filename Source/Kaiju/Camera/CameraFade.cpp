#include "Camera/CameraFade.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCityEffects.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/PrimitiveComponent.h"
#include "Engine/World.h"
#include "GeometryCollection/GeometryCollectionComponent.h"
#include "GeometryCollection/GeometryCollectionObject.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"

namespace
{
	/** Completely: grain over the fight is worse than a missing wall. The material leaves the foot of the building. */
	constexpr double MostFade = 1.0;
	constexpr double FadeOutTime = 0.2;
	/** Nobody wants to see the inside of a wall: around the lens it goes away completely, and at once. */
	constexpr double GoneTime = 0.06;
	constexpr double FadeInTime = 0.4;
	/** Stays faded this long after it is out of the way, so edges don't flicker. */
	constexpr double Hold = 0.25;
	/** M_Building reads the fade from here. */
	constexpr int32 FadeSlot = 0;

	void Show(const void* Viewer, AActor& Building, double Fade)
	{
		if (ADestructibleBuilding* Real = Cast<ADestructibleBuilding>(&Building))
		{
			Real->SetFade(Viewer, Fade);
			return;
		}
		if (UGeometryCollectionComponent* Debris = Cast<UGeometryCollectionComponent>(Building.GetRootComponent()))
		{
			UKaijuCitySubsystem* City = Building.GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
			const TArray<TObjectPtr<UMaterialInterface>>& Plain = Debris->GetRestCollection()->Materials;
			for (int32 Slot = 0; City && Slot < Plain.Num(); ++Slot)
			{
				UMaterialInterface* Shown = Fade > 0.0 ? City->SeeThrough(Plain[Slot]) : Plain[Slot].Get();
				if (Debris->GetMaterial(Slot) != Shown)
				{
					Debris->SetMaterial(Slot, Shown);
				}
			}
			ADestructibleBuilding::LetLightThrough(*Debris, Fade);
		}
		Building.ForEachComponent<UPrimitiveComponent>(false, [Fade](UPrimitiveComponent* Part) { Part->SetCustomPrimitiveDataFloat(FadeSlot, Fade); });
	}
}

void FCameraFade::Update(const AMonsterCharacter& Monster, const FVector& Camera, double Dt)
{
	const double Height = Monster.GetData()->Height * Kaiju::Metre;
	const FVector Feet = Monster.GetFeet();
	const FVector Right = FVector::CrossProduct(FVector::UpVector, Feet - Camera).GetSafeNormal();
	const FVector Targets[] = {
		Feet + FVector(0, 0, Height * 0.15), Feet + FVector(0, 0, Height * 0.5), Feet + FVector(0, 0, Height * 0.9),
		Feet + FVector(0, 0, Height * 0.5) + Right * Height * 0.25, Feet + FVector(0, 0, Height * 0.5) - Right * Height * 0.25
	};

	TSet<AActor*> InTheWay;
	/** The camera is in there */
	TSet<AActor*> Around;
	const FCollisionQueryParams Params(SCENE_QUERY_STAT(KaijuCameraFade), false, &Monster);
	for (const FVector& Target : Targets)
	{
		// Stops short of the monster, so what stands beside or behind it stays solid.
		const FVector End = Target - (Target - Camera).GetSafeNormal() * Height * 0.2;
		TArray<FHitResult> Hits;
		Monster.GetWorld()->SweepMultiByObjectType(Hits, Camera, End, FQuat::Identity, FCollisionObjectQueryParams(ECC_Building),
			FCollisionShape::MakeSphere(Height * 0.06), Params);
		for (const FHitResult& Hit : Hits)
		{
			if (AActor* Building = Hit.GetActor())
			{
				InTheWay.Add(Building);
				if (Hit.bStartPenetrating)
				{
					Around.Add(Building);
				}
			}
		}
	}
	// What is coming down or lies about in pieces has no walls to find any more.
	const FVector Middle = Targets[1] - (Targets[1] - Camera).GetSafeNormal() * Height * 0.2;
	if (const UKaijuCitySubsystem* City = Monster.GetWorld()->GetSubsystem<UKaijuCitySubsystem>())
	{
		for (ADestructibleBuilding* Building : City->GetBuildings())
		{
			if (Building && Building->TopIsBetween(Camera, Middle))
			{
				InTheWay.Add(Building);
				if (Building->TopIsBetween(Camera, Camera))
				{
					Around.Add(Building);
				}
			}
		}
	}
	if (const UKaijuCityEffects* Effects = Monster.GetWorld()->GetSubsystem<UKaijuCityEffects>())
	{
		Effects->ForEachDebris([&](UGeometryCollectionComponent& Debris)
		{
			const FBox Box = Debris.Bounds.GetBox();
			const bool bInside = Box.IsInsideOrOn(Camera);
			if (bInside || FMath::LineBoxIntersection(Box, Camera, Middle, Middle - Camera))
			{
				InTheWay.Add(Debris.GetOwner());
				if (bInside)
				{
					Around.Add(Debris.GetOwner());
				}
			}
		});
	}

	for (AActor* Building : InTheWay)
	{
		if (!Faded.ContainsByPredicate([Building](const FFaded& One) { return One.Building == Building; }))
		{
			Faded.Add({ Building });
		}
	}
	for (int32 I = Faded.Num() - 1; I >= 0; --I)
	{
		FFaded& One = Faded[I];
		AActor* Building = One.Building.Get();
		if (!Building)
		{
			Faded.RemoveAtSwap(I);
			continue;
		}
		One.Clear = InTheWay.Contains(Building) ? 0.0 : One.Clear + Dt;
		const double Before = One.Fade;
		const bool bAround = Around.Contains(Building);
		One.Fade = bAround ? FMath::Min(1.0, One.Fade + Dt / GoneTime)
			: One.Clear <= 0.0 ? FMath::FInterpConstantTo(One.Fade, MostFade, Dt, MostFade / FadeOutTime)
			: One.Clear > Hold ? FMath::Max(0.0, One.Fade - Dt * MostFade / FadeInTime) : One.Fade;
		if (One.Fade != Before)
		{
			Show(this, *Building, One.Fade);
		}
		if (One.Fade <= 0.0 && One.Clear > 0.0)
		{
			Faded.RemoveAtSwap(I);
		}
	}
}

void FCameraFade::Clear()
{
	for (const FFaded& One : Faded)
	{
		if (AActor* Building = One.Building.Get())
		{
			Show(this, *Building, 0.0);
		}
	}
	Faded.Reset();
}

double FCameraFade::FadeOf(const AActor* Building) const
{
	const FFaded* Found = Faded.FindByPredicate([Building](const FFaded& One) { return One.Building == Building; });
	return Found ? Found->Fade : 0.0;
}
