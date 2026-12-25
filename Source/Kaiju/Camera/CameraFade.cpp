#include "Camera/CameraFade.h"
#include "City/BackdropPiece.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCityEffects.h"
#include "City/KaijuCitySubsystem.h"
#include "City/MooredShip.h"
#include "Engine/OverlapResult.h"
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
	/** Metres. A wall this near to the lens fills half of the picture. */
	constexpr double LensRoom = 5.0;
	/** Metres. Whatever hides a rival at arm's length goes. */
	constexpr double ArmsLength = 45.0;
	/** Metres beyond the own monster within which something may still go for the sake of a rival further away */
	constexpr double Beyond = 6.0;
	/** A camera on the move already clears the view it will have in so many seconds, or half a wall is in the picture before it goes. */
	constexpr double Foresight = 0.25;
	/** m/s. Below this a wall has time enough. */
	constexpr double Swings = 15.0;
	/** How quickly its speed is believed. Shaking is not moving. */
	constexpr double SpeedRate = 14.0;
	/** Seconds. After a longer gap it was a cut. */
	constexpr double LongestStep = 0.15;

	void Show(int32 Viewer, AActor& Building, double Fade)
	{
		if (ADestructibleBuilding* Real = Cast<ADestructibleBuilding>(&Building))
		{
			Real->SetFade(Viewer, Fade);
		}
		else if (ABackdropPiece* Piece = Cast<ABackdropPiece>(&Building))
		{
			Piece->SetFade(Viewer, Fade);
		}
		else if (AMooredShip* Ship = Cast<AMooredShip>(&Building))
		{
			Ship->SetFade(Viewer, Fade);
		}
		else if (UGeometryCollectionComponent* Debris = Cast<UGeometryCollectionComponent>(Building.GetRootComponent()))
		{
			FSeenThrough Seen = FSeenThrough::Of(*Debris);
			Seen.Fades[Viewer] = Fade;
			const TArray<TObjectPtr<UMaterialInterface>>& Plain = Debris->GetRestCollection()->Materials;
			Seen.Show(*Debris, [&Plain](int32 Slot) { return Plain.IsValidIndex(Slot) ? Plain[Slot].Get() : nullptr; });
		}
		else
		{
			// The gray boxes of the gym: M_Building reads this number.
			Building.ForEachComponent<UPrimitiveComponent>(false, [Fade](UPrimitiveComponent* Part) { Part->SetCustomPrimitiveDataFloat(0, Fade); });
		}
	}

	/** Everything with walls between the camera and a place. Around gets what the camera is inside of. */
	void Look(const UWorld& World, const FVector& Camera, const FVector& End, double Wide, TSet<AActor*>& InTheWay, TSet<AActor*>& Around)
	{
		TArray<FHitResult> Hits;
		World.SweepMultiByObjectType(Hits, Camera, End, FQuat::Identity, FCollisionObjectQueryParams(ECC_Building), FCollisionShape::MakeSphere(Wide),
			FCollisionQueryParams(SCENE_QUERY_STAT(KaijuCameraFade), false));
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

	/** Short of someone, so that what stands beside or behind them stays solid. */
	FVector ShortOf(const FVector& Target, const FVector& Camera, double By)
	{
		return Target - (Target - Camera).GetClampedToMaxSize(By);
	}
}

void FCameraFade::Update(const AMonsterCharacter& Monster, const FVector& Camera, double Dt, int32 Viewer, const AMonsterCharacter* Rival)
{
	if (Viewer != Player)
	{
		Clear();
		Player = Viewer;
	}
	const UWorld& World = *Monster.GetWorld();
	const UMonsterData& Body = *Monster.GetData();
	const double Height = Body.Height * Kaiju::Metre;
	const FVector Feet = Monster.GetFeet();
	const FVector Right = FVector::CrossProduct(FVector::UpVector, Feet - Camera).GetSafeNormal();
	const FVector Along = Monster.GetActorForwardVector() * Kaiju::Metre;
	const FVector Middle = Feet + FVector(0, 0, Height * 0.5);
	const FVector Targets[] = {
		Feet + FVector(0, 0, Height * 0.15), Middle, Feet + FVector(0, 0, Height * 0.9), Middle + Right * Height * 0.25, Middle - Right * Height * 0.25,
		// A wolf is longer than she is wide, and her head is what counts.
		Feet + Along * Body.Front * 0.85 + FVector(0, 0, Height * 0.75), Feet - Along * Body.Back * 0.7 + FVector(0, 0, Height * 0.4)
	};

	TSet<AActor*> InTheWay;
	/** The camera is in there */
	TSet<AActor*> Around;
	for (const FVector& Target : Targets)
	{
		Look(World, Camera, ShortOf(Target, Camera, Height * 0.2), Height * 0.06, InTheWay, Around);
	}
	const bool bGoesOn = Last.IsSet() && Dt > 0.0 && Dt < LongestStep;
	Speed = bGoesOn ? FMath::Lerp((Camera - *Last) / Dt, Speed, FMath::Exp(-SpeedRate * Dt)) : Dt > 0.0 ? FVector::ZeroVector : Speed;
	Last = Camera;
	if (Speed.Size() > Swings * Kaiju::Metre)
	{
		TSet<AActor*> NotYet;
		for (const double Share : { 0.5, 1.0 })
		{
			const FVector Soon = Camera + Speed * Foresight * Share, Moves = Monster.GetVelocity() * Foresight * Share;
			for (int32 I = 0; I < 3; ++I)
			{
				Look(World, Soon, ShortOf(Targets[I] + Moves, Soon, Height * 0.2), Height * 0.06, InTheWay, NotYet);
			}
		}
	}
	if (Rival && Rival->GetData())
	{
		// A house on the way to a rival stays, or people would run into nothing. One that only hides them goes.
		const double Tall = Rival->GetData()->Height * Kaiju::Metre;
		const double Reach = FVector::Dist2D(Rival->GetFeet(), Feet) < ArmsLength * Kaiju::Metre ? UE_BIG_NUMBER : FVector::Dist2D(Camera, Feet) + Beyond * Kaiju::Metre;
		for (const double High : { 0.45, 0.85 })
		{
			const FVector End = ShortOf(Rival->GetFeet() + FVector(0, 0, Tall * High), Camera, Tall * 0.3);
			Look(World, Camera, Camera + (End - Camera).GetClampedToMaxSize(Reach), 1.5 * Kaiju::Metre, InTheWay, Around);
		}
	}
	TArray<FOverlapResult> Near;
	World.OverlapMultiByObjectType(Near, Camera, FQuat::Identity, FCollisionObjectQueryParams(ECC_Building), FCollisionShape::MakeSphere(LensRoom * Kaiju::Metre),
		FCollisionQueryParams(SCENE_QUERY_STAT(KaijuCameraFade), false));
	for (const FOverlapResult& One : Near)
	{
		if (AActor* Building = One.GetActor())
		{
			InTheWay.Add(Building);
			Around.Add(Building);
		}
	}
	// What is coming down or lies about in pieces has no walls to find any more.
	const FVector Chest = ShortOf(Middle, Camera, Height * 0.2);
	if (const UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>())
	{
		for (ADestructibleBuilding* Building : City->GetBuildings())
		{
			if (Building && Building->TopIsBetween(Camera, Chest))
			{
				InTheWay.Add(Building);
				if (Building->TopIsBetween(Camera, Camera))
				{
					Around.Add(Building);
				}
			}
		}
	}
	if (const UKaijuCityEffects* Effects = World.GetSubsystem<UKaijuCityEffects>())
	{
		Effects->ForEachDebris([&](UGeometryCollectionComponent& Debris)
		{
			const FBox Box = Debris.Bounds.GetBox();
			const bool bInside = Box.IsInsideOrOn(Camera);
			if (bInside || FMath::LineBoxIntersection(Box, Camera, Chest, Chest - Camera))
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
			Show(Player, *Building, One.Fade);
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
			Show(Player, *Building, 0.0);
		}
	}
	Faded.Reset();
	Last.Reset();
	Speed = FVector::ZeroVector;
}

double FCameraFade::FadeOf(const AActor* Building) const
{
	const FFaded* Found = Faded.FindByPredicate([Building](const FFaded& One) { return One.Building == Building; });
	return Found ? Found->Fade : 0.0;
}
