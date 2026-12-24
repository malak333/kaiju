#pragma once

#include "CoreMinimal.h"
#include "Engine/EngineTypes.h"

/** Rules and data use metres; Unreal uses centimetres. Convert only where the two meet. */
namespace Kaiju
{
	inline constexpr double Metre = 100.0;
}

/** Object types from DefaultEngine.ini. Ground stays WorldStatic, and street props are WorldDynamic. */
inline constexpr ECollisionChannel ECC_Building = ECC_GameTraceChannel1;
inline constexpr ECollisionChannel ECC_Rubble = ECC_GameTraceChannel2;
