#pragma once

#include "CoreMinimal.h"

class ADestructibleBuilding;
class UBuildingData;
class UWorld;

/**
 * Blocks of buildings with avenues and streets between them, for trying things out where there is no city yet. The switch
 * -KaijuTestCity puts one into any map, and tests make their own.
 */
namespace KaijuTestCity
{
	/** Every type of building the project has, or plain blocks without a look */
	KAIJU_API TArray<UBuildingData*> FindTypes();
	/** So many blocks along X and Y round the middle of the map. The street through the middle stays free. */
	KAIJU_API int32 Build(UWorld& World, const TArray<UBuildingData*>& Types, int32 BlocksX, int32 BlocksY, int32 Seed);
}
