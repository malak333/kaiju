#pragma once

#include "Effects/DustBurst.h"
#include "Subsystems/WorldSubsystem.h"
#include "KaijuEffects.generated.h"

class AMonsterCharacter;
class USoundEffectSubmixPreset;
class UAudioComponent;
class UInstancedStaticMeshComponent;
class UKaijuEffectsData;
class USoundAttenuation;
class USoundBase;
struct FBodyEvents;
struct FKaijuHitEvent;

/** Origin in centimetres, strength 0 to 1, and how many metres away it is still felt. */
DECLARE_MULTICAST_DELEGATE_ThreeParams(FKaijuShake, const FVector& /*Origin*/, double /*Strength*/, double /*Reach*/);
/** A foot came down there, in metres, this hard from 0 to 1. */
DECLARE_MULTICAST_DELEGATE_ThreeParams(FKaijuStep, const AMonsterCharacter&, const FVector&, double);

/** Dust, sound and shake. It listens to what the rules decided and to the feet, and nothing in the rules ever reads it. */
UCLASS()
class KAIJU_API UKaijuEffects : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** Feet landing, a body coming down, a blow being swung. */
	void ReactToBody(const AMonsterCharacter& Monster, const FBodyEvents& Events);

	/** Places in metres. Drift is added to every puff. On the street it goes outwards; out of a blow it goes all round the Way of that blow. */
	void Burst(const FDustBurst& Dust, const FVector& At, double Strength, const FVector& Drift = FVector::ZeroVector, const FVector& Way = FVector::ZeroVector);
	/** The same on the water of the harbour. A burst that starts under water turns into one of these by itself. Large is 1 for a foot. */
	void Splash(const FVector& At, double Large, double Strength, const FVector& Drift = FVector::ZeroVector);
	void Play(const TArray<TObjectPtr<USoundBase>>& Sounds, const FVector& At, double Volume, double From = 0.0);
	/** The same for a sound that has to be moved or cut off later */
	UAudioComponent* Start(const TArray<TObjectPtr<USoundBase>>& Sounds, const FVector& At, double Volume);

	FKaijuShake OnShake;
	FKaijuStep OnStep;
	/** A whole body came down there, thrown or beaten. All of it is on the ground now. */
	FKaijuStep OnDown;

	const UKaijuEffectsData& GetData() const { return *Data; }

	/** For tests */
	int32 CountPuffs() const { return Puffs.Num(); }

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	/** The last thing that happens to every sound */
	void Master();

	UPROPERTY()
	TArray<TObjectPtr<USoundEffectSubmixPreset>> Mastering;

	struct FPuff
	{
		/** Metres */
		FVector At;
		FVector Speed;
		float Size;
		float Growth;
		float Age;
		float Life;
		float Thickness;
		float Seed;
		float Shade;
	};
	struct FPiece
	{
		FVector At;
		FVector Speed;
		FVector Axis;
		float Size;
		float Spin;
		float Turned;
		float Age;
		float Ground;
		bool bWater;
	};

	/** Whoever tips over from standing hits the street when its shoulders do, and not when it loses its feet. */
	void WaitForBody(const AMonsterCharacter& Monster);
	void ReactToHit(const FKaijuHitEvent& Event);
	void ReactToWave(const FVector& Origin, double Radius);
	/** Never the same one twice in a row */
	USoundBase* Pick(const TArray<TObjectPtr<USoundBase>>& Sounds);
	void Draw();
	UInstancedStaticMeshComponent* MakeLayer(AActor& Actor, class UStaticMesh* Mesh, class UMaterialInterface* Material, int32 Numbers);

	UPROPERTY()
	TObjectPtr<UKaijuEffectsData> Data;

	UPROPERTY()
	TObjectPtr<USoundAttenuation> Hearing;

	UPROPERTY()
	TObjectPtr<UInstancedStaticMeshComponent> PuffLayer;

	UPROPERTY()
	TObjectPtr<UInstancedStaticMeshComponent> PieceLayer;

	TArray<FPuff> Puffs;
	TArray<FPiece> Pieces;
	int32 ShownPuffs = 0;
	int32 ShownPieces = 0;
	double LastSplash = -1.0;
	/** Bodies on their way to the ground, and for how many seconds */
	TMap<TWeakObjectPtr<const AMonsterCharacter>, double> Tipping;
	/** Where each sliding monster last left dust, in metres */
	TMap<TWeakObjectPtr<const AMonsterCharacter>, FVector> Slides;
	TMap<const void*, int32> LastPlayed;
	FRandomStream Random { 4711 };
};
