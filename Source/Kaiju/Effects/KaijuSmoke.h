#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuSmoke.generated.h"

class ADestructibleBuilding;
class UInstancedStaticMeshComponent;
class UKaijuEffectsData;
class UBuildingData;
class UMaterialInterface;
class UPointLightComponent;
struct FCityEvent;

/** A floor burns in every damaged building: smoke leaves the wall, climbs it, spreads, pales and leans with the wind. It decides nothing. */
UCLASS()
class KAIJU_API UKaijuSmoke : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/**
	 * How far a puff has come this many seconds after it left the wall, in metres. Out is the way the wall faces and Wall how much
	 * of it is left above the fire: the wind can press the smoke against it, but not through it.
	 */
	static FVector Path(double Time, const FVector2D& Out, double Wall, const FVector2D& Wind);
	/** m/s, before a storm and in the middle of it */
	static FVector2D WindIn(double Storm);

	/** A place on a wall, in the building's own directions and in metres from the middle of its ground */
	struct FHearth
	{
		FVector Foot;
		FVector2D Out;
		/** To each side along the wall, and into it */
		double Wide;
		double Deep;
	};
	/** Where a building burns after a blow: in the hole nearest to it, or without one Above metres higher up the wall. */
	static FHearth HearthOf(const UBuildingData& Kind, const FVector& Blow, double Above);

	/** For tests */
	int32 CountColumns() const { return Columns.Num(); }
	int32 CountPuffs() const;

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	struct FColumn
	{
		TWeakObjectPtr<const ADestructibleBuilding> Building;
		/** Metres */
		FVector Foot;
		FVector2D Out;
		double Wide;
		double Deep;
		double Wall;
		double Age = 0.0;
		/** When the fire went out. What has already risen thins out. */
		double OutAt = 1e9;
		/** 0 while a camera looks through the building */
		double Seen = 1.0;
		TWeakObjectPtr<UInstancedStaticMeshComponent> Puffs;
		TWeakObjectPtr<UInstancedStaticMeshComponent> Flames;
		TWeakObjectPtr<UPointLightComponent> Fire;
	};

	void React(const FCityEvent& Event);
	void Kindle(const ADestructibleBuilding& Building, const FVector& At);
	void Light(FColumn& One, AActor& Actor);
	void Draw(FColumn& One);

	UPROPERTY()
	TObjectPtr<UKaijuEffectsData> Look;

	UPROPERTY()
	TObjectPtr<UMaterialInterface> FlameMaterial;

	TArray<FColumn> Columns;
	/** Where the last blow landed, which is where it burns if that was enough */
	TWeakObjectPtr<const ADestructibleBuilding> Struck;
	FVector StruckAt = FVector::ZeroVector;
	double Storm = 0.0;
	FRandomStream Random { 451 };
};
