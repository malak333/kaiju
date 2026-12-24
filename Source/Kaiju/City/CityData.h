#pragma once

#include "Effects/DustBurst.h"
#include "Engine/DataAsset.h"
#include "Rules/BuildingRules.h"
#include "CityData.generated.h"

class UMaterialInterface;
class USoundBase;
class UStaticMesh;

USTRUCT(BlueprintType)
struct KAIJU_API FSoundSet
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> Sounds;
};

/** Every number of the city as a whole, and what its destruction looks and sounds like. */
UCLASS(BlueprintType)
class KAIJU_API UCityData : public UDataAsset
{
	GENERATED_BODY()

public:
	UCityData();

	UPROPERTY(EditAnywhere, Category = "Buildings")
	FBuildingToughness Weak;

	UPROPERTY(EditAnywhere, Category = "Buildings")
	FBuildingToughness Medium;

	UPROPERTY(EditAnywhere, Category = "Buildings")
	FBuildingToughness Strong;

	UPROPERTY(EditAnywhere, Category = "Buildings", meta = (ShowOnlyInnerProperties))
	FBuildingFallStats Fall;

	/** Running on its own feet, a monster goes through weak buildings from this speed up, and loses this share of what a launch would. */
	UPROPERTY(EditAnywhere, Category = "Buildings")
	float WadeSpeed = 8.f;

	UPROPERTY(EditAnywhere, Category = "Buildings")
	float WadeLoss = 0.35f;

	/** Blows reach a building this far to each side of straight ahead at most, in degrees. */
	UPROPERTY(EditAnywhere, Category = "Buildings")
	float StrikeArc = 50.f;

	/** m/s for a blow that has no speed of its own, for a monster of mass 1. */
	UPROPERTY(EditAnywhere, Category = "Buildings")
	float LightPush = 8.f;

	/** What is left standing takes this share of the building's health. Weak ones leave nothing. */
	UPROPERTY(EditAnywhere, Category = "Buildings")
	float StumpHealth = 0.6f;

	/** One pile of rubble for this many metres of fallen building, and never more than the most. */
	UPROPERTY(EditAnywhere, Category = "Rubble")
	float PileEvery = 32.f;

	UPROPERTY(EditAnywhere, Category = "Rubble")
	int32 MostPiles = 5;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Rubble")
	TArray<TObjectPtr<UStaticMesh>> RubbleMeshes;

	const FBuildingToughness& Toughness(EBuildingClass Class) const
	{
		return Class == EBuildingClass::Weak ? Weak : Class == EBuildingClass::Medium ? Medium : Strong;
	}
};
