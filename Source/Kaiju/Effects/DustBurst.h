#pragma once

#include "CoreMinimal.h"
#include "DustBurst.generated.h"

/** Dust and grit thrown up at once. Metres, m/s and seconds. */
USTRUCT(BlueprintType)
struct KAIJU_API FDustBurst
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Dust")
	int32 Puffs = 8;

	/** How wide a puff starts, and how many times wider it ends. */
	UPROPERTY(EditAnywhere, Category = "Dust")
	float Size = 5.f;

	UPROPERTY(EditAnywhere, Category = "Dust")
	float Growth = 2.8f;

	/** How far from the middle they start. */
	UPROPERTY(EditAnywhere, Category = "Dust")
	float Radius = 4.f;

	/** Outwards along the ground, and up. */
	UPROPERTY(EditAnywhere, Category = "Dust")
	float Speed = 14.f;

	UPROPERTY(EditAnywhere, Category = "Dust")
	float Rise = 3.f;

	UPROPERTY(EditAnywhere, Category = "Dust")
	float Life = 2.f;

	UPROPERTY(EditAnywhere, Category = "Dust")
	float Thickness = 0.5f;

	/** 0 is street dust, 1 is dark smoke, -1 is white steam. */
	UPROPERTY(EditAnywhere, Category = "Dust")
	float Shade = 0.f;

	/** Pieces of street that fly up and fall back, and how wide they are. */
	UPROPERTY(EditAnywhere, Category = "Grit")
	int32 Pieces = 0;

	UPROPERTY(EditAnywhere, Category = "Grit")
	float PieceSize = 0.6f;

	UPROPERTY(EditAnywhere, Category = "Grit")
	float PieceSpeed = 14.f;

	static FDustBurst Make(int32 Puffs, float Size, float Growth, float Radius, float Speed, float Rise, float Life, float Thickness, int32 Pieces, float PieceSize, float PieceSpeed);
};
