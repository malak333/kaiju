#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuCityEffects.generated.h"

class ADestructibleBuilding;
class AMonsterCharacter;
class UAudioComponent;
class UBuildingData;
class UCityData;
class UDecalComponent;
class UGeometryCollectionComponent;
class UKaijuEffects;
class UMaterialInstanceDynamic;
struct FCityEvent;

/** What breaking buildings look and sound like: groans, the shadow on the street, dust, debris and glass. It decides nothing. */
UCLASS()
class KAIJU_API UKaijuCityEffects : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** For tests */
	int32 CountMarks() const { return Marks.Num(); }

	/** The broken buildings that still lie about, for the camera to see through */
	void ForEachDebris(TFunctionRef<void(UGeometryCollectionComponent&)> Do) const;

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	/** The shadow of a building that is about to land there */
	struct FMark
	{
		TWeakObjectPtr<const ADestructibleBuilding> Building;
		TWeakObjectPtr<UDecalComponent> Decal;
		TWeakObjectPtr<UMaterialInstanceDynamic> Paint;
		TWeakObjectPtr<UAudioComponent> Sound;
		double Shown = 0.0;
		double DustAt = 0.0;
	};
	/** Dust that keeps welling up where a building came down */
	struct FCloud
	{
		FVector Hinge;
		FVector Way;
		double Reach;
		double HalfWidth;
		double Size;
		double Age = 0.0;
		double Next = 0.0;
	};
	struct FDebris
	{
		TWeakObjectPtr<UGeometryCollectionComponent> Pieces;
		FCloud Dust;
		double Age = 0.0;
		bool bSinking = false;
	};

	void React(const FCityEvent& Event);
	void Mark(const ADestructibleBuilding& Building);
	void Unmark(const ADestructibleBuilding& Building);
	void Scatter(const ADestructibleBuilding& Building, const FCloud& Dust);
	/** Makes every kind of debris once and throws it away again. The engine prepares each on its first use, and that takes longer than a frame. */
	void Prepare(UWorld& World);
	static UGeometryCollectionComponent* Lay(UWorld& World, const UBuildingData& Kind, const FTransform& Where, const FVector& Speed, const FVector& Spin, const FLinearColor& Tint);
	void RattleWindows();
	/** Loads what the buildings near a monster, or in the way of a falling one, can turn into. Too late, and they show as a few huge triangles. */
	void LoadAhead(double Dt);
	/** Cars under a foot are flat, and those beside it are kicked aside. */
	void StepOnCars(const AMonsterCharacter& Monster, const FVector& Step, double Strength);
	/** The same under a whole body: flat wherever it lies, and kicked aside when it lands. */
	void LieOnCars(const AMonsterCharacter& Monster, bool bLands);
	void Flatten(UPrimitiveComponent& Car, const FVector& At);
	void Kick(UPrimitiveComponent& Car, const FVector& Way);
	/** Nothing is left to see of cars under a fallen building. */
	void BuryCars(const ADestructibleBuilding& Building);

	UPROPERTY()
	TObjectPtr<const UCityData> Data;
	UPROPERTY()
	TObjectPtr<UKaijuEffects> Effects;

	TArray<FMark> Marks;
	TArray<FDebris> Debris;
	TArray<FCloud> Clouds;
	double GlassRest = 0.0;
	double NextLoad = 0.0;
	double LieRest = 0.0;
	FRandomStream Random { 1933 };
};
