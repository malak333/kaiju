#pragma once

#include "CoreMinimal.h"

class AMonsterCharacter;

/** Lets the camera see its monster through buildings, instead of jumping in front of them. */
class FCameraFade
{
public:
	void Update(const AMonsterCharacter& Monster, const FVector& Camera, double Dt);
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
};
