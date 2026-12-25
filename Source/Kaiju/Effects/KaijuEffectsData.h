#pragma once

#include "Effects/DustBurst.h"
#include "Engine/DataAsset.h"
#include "KaijuEffectsData.generated.h"

class UMaterialInterface;
class USoundAttenuation;
class USoundBase;
class UStaticMesh;

/** What the fight looks and sounds like, apart from the monsters themselves. Change it in the editor and play again. */
UCLASS(BlueprintType)
class KAIJU_API UKaijuEffectsData : public UDataAsset
{
	GENERATED_BODY()

public:
	UPROPERTY(EditAnywhere, Category = "Look")
	TObjectPtr<UMaterialInterface> DustMaterial;

	/** Plumes of water, and foam: see UKaijuSpray */
	UPROPERTY(EditAnywhere, Category = "Look")
	TObjectPtr<UMaterialInterface> SprayMaterial;

	UPROPERTY(EditAnywhere, Category = "Look")
	TObjectPtr<UStaticMesh> DustMesh;

	UPROPERTY(EditAnywhere, Category = "Look")
	TObjectPtr<UStaticMesh> GritMesh;

	UPROPERTY(EditAnywhere, Category = "Look")
	TObjectPtr<UMaterialInterface> GritMaterial;

	/** Decals of broken street. Any of them, turned any way, for a blow of any size. */
	UPROPERTY(EditAnywhere, Category = "Look")
	TArray<TObjectPtr<UMaterialInterface>> Cracks;

	/** The same for the feet of someone heavy */
	UPROPERTY(EditAnywhere, Category = "Look")
	TArray<TObjectPtr<UMaterialInterface>> Footprints;

	UPROPERTY(EditAnywhere, Category = "Dust")
	FDustBurst LightHit;

	UPROPERTY(EditAnywhere, Category = "Dust")
	FDustBurst HeavyHit;

	UPROPERTY(EditAnywhere, Category = "Dust")
	FDustBurst Wave;

	UPROPERTY(EditAnywhere, Category = "Dust")
	FDustBurst Crash;

	UPROPERTY(EditAnywhere, Category = "Dust")
	FDustBurst Down;

	/** Every few metres while a body slides. */
	UPROPERTY(EditAnywhere, Category = "Dust")
	FDustBurst Slide;

	UPROPERTY(EditAnywhere, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> LightHitSounds;

	UPROPERTY(EditAnywhere, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> HeavyHitSounds;

	UPROPERTY(EditAnywhere, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> WaveSounds;

	UPROPERTY(EditAnywhere, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> CrashSounds;

	UPROPERTY(EditAnywhere, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> DownSounds;

	/** Full volume within the first distance, silent at the second. Metres. */
	UPROPERTY(EditAnywhere, Category = "Sound")
	FVector2D Hearing = FVector2D(110.0, 1400.0);

	UKaijuEffectsData();
};
