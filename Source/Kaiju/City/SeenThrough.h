#pragma once

#include "CoreMinimal.h"

class UMaterialInterface;
class UPrimitiveComponent;

/**
 * How far each of the two players' cameras sees through one thing, from 0 (solid) to 1 (gone). The see-through materials know
 * which half of the screen they are drawn in and read that player's number, so nobody loses a house to somebody else's camera.
 */
struct KAIJU_API FSeenThrough
{
	double Fades[2] = {};

	bool Any() const { return Fades[0] > 0.0 || Fades[1] > 0.0; }

	/** What this one shows right now */
	static FSeenThrough Of(const UPrimitiveComponent& Part);

	/** Plain gives the solid material of a slot. */
	void Show(UPrimitiveComponent& Part, TFunctionRef<UMaterialInterface*(int32)> Plain) const;
};
