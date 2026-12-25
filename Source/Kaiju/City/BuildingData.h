#pragma once

#include "Engine/DataAsset.h"
#include "Rules/BuildingRules.h"
#include "BuildingData.generated.h"

class UGeometryCollection;
class UStaticMesh;

/** One box of the solid shape. A tower that steps back near the top is two or three of them. Metres. */
USTRUCT(BlueprintType)
struct KAIJU_API FBuildingTier
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	FVector2D Size = FVector2D(40.0, 34.0);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	float Bottom = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	float Top = 27.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	FVector2D Center = FVector2D::ZeroVector;
};

/** A hole in the damaged model: its middle, and how far it reaches from there. Metres. */
USTRUCT(BlueprintType)
struct KAIJU_API FBuildingHole
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	FVector Middle = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	FVector Reach = FVector(5.0);
};

/** One type of building. All four meshes share one origin: the middle of the footprint, on the ground. */
UCLASS(BlueprintType)
class KAIJU_API UBuildingData : public UDataAsset
{
	GENERATED_BODY()

public:
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	EBuildingClass Class = EBuildingClass::Weak;

	/** Metres, without masts */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	float Height = 27.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	FVector2D Size = FVector2D(44.0, 34.0);

	/** Everything above this height falls over. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	float Cut = 6.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	TArray<FBuildingTier> Tiers;

	/** Where it can burn once it is damaged */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Building")
	TArray<FBuildingHole> Holes;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Look")
	TObjectPtr<UStaticMesh> Intact;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Look")
	TObjectPtr<UStaticMesh> Damaged;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Look")
	TObjectPtr<UStaticMesh> Stump;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Look")
	TObjectPtr<UStaticMesh> Top;

	/** The falling part in pieces */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Look")
	TObjectPtr<UGeometryCollection> Debris;

	/** A plain block, for tests. */
	static UBuildingData* MakeBlock(EBuildingClass Class, const FVector2D& Size, double Height, double Cut);
};
