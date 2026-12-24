#include "Camera/CameraFade.h"
#include "City/DestructibleBuilding.h"
#include "Components/PrimitiveComponent.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"

namespace
{
	/** Enough to read the fight through it, and still see that a building is there. */
	constexpr double MostFade = 0.85;
	constexpr double FadeOutTime = 0.2;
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
			}
		}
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
		One.Fade = One.Clear <= 0.0 ? FMath::Min(MostFade, One.Fade + Dt * MostFade / FadeOutTime)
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
