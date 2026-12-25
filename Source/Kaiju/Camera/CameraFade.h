#pragma once

#include "CoreMinimal.h"

class AMonsterCharacter;

/** Lets the camera see its monster through buildings, instead of jumping in front of them. */
class FCameraFade
{
public:
	/** Viewer is the player who looks through this camera, 0 or 1. Rival is somebody else who should be seen too, or null. */
	void Update(const AMonsterCharacter& Monster, const FVector& Camera, double Dt, int32 Viewer = 0, const AMonsterCharacter* Rival = nullptr);
	void Clear();

	/** How far a building has faded, 0 to 1 */
	double FadeOf(const AActor* Building) const;

private:
	struct FFaded
	{
		TWeakObjectPtr<AActor> Building;
		double Fade = 0.0;
		/** Seconds since it was last in the way */
		double Clear = 0.0;
	};

	TArray<FFaded> Faded;
	int32 Player = 0;
	/** Where the camera was, and how it moves, in centimetres a second */
	TOptional<FVector> Last;
	FVector Speed = FVector::ZeroVector;
};
