#include "City/SeenThrough.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/PrimitiveComponent.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"

namespace
{
	/** Custom primitive data, read by fade_mask in make_city.py: the left or only half of the screen, and the right one */
	constexpr int32 Slots[2] = { 0, 5 };
	/** The shadow on the street stays until the thing itself is all but gone. */
	constexpr double ShadowUntil = 0.86;
}

FSeenThrough FSeenThrough::Of(const UPrimitiveComponent& Part)
{
	FSeenThrough Seen;
	const TArray<float>& Data = Part.GetCustomPrimitiveData().Data;
	for (int32 I = 0; I < 2; ++I)
	{
		Seen.Fades[I] = Data.IsValidIndex(Slots[I]) ? Data[Slots[I]] : 0.0;
	}
	return Seen;
}

void FSeenThrough::Show(UPrimitiveComponent& Part, TFunctionRef<UMaterialInterface*(int32)> Plain) const
{
	for (int32 I = 0; I < 2; ++I)
	{
		Part.SetCustomPrimitiveDataFloat(Slots[I], Fades[I]);
	}
	UKaijuCitySubsystem* City = Part.GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	for (int32 Slot = 0; City && Slot < Part.GetNumMaterials(); ++Slot)
	{
		UMaterialInterface* Solid = Plain(Slot);
		UMaterialInterface* Shown = Any() ? City->SeeThrough(Solid) : Solid;
		if (Part.GetMaterial(Slot) != Shown)
		{
			Part.SetMaterial(Slot, Shown);
		}
	}
	// Otherwise whoever is inside is a black shape in a black hole.
	Part.SetAffectDistanceFieldLighting(!Any());
	Part.SetAffectDynamicIndirectLighting(!Any());
	// What the other player still sees keeps its shadow.
	const UGameInstance* Game = Part.GetWorld()->GetGameInstance();
	const double Least = Game && Game->GetNumLocalPlayers() > 1 ? FMath::Min(Fades[0], Fades[1]) : Fades[0];
	Part.SetCastShadow(Least <= ShadowUntil);
}
