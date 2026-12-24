#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuCityEffects.generated.h"

class ADestructibleBuilding;
class AGeometryCollectionActor;
class UAudioComponent;
class UCityData;
class UDecalComponent;
class UKaijuEffects;
class UMaterialInstanceDynamic;
struct FCityEvent;

/** What breaking buildings look and sound like: groans, the shadow on the street, dust, debris, smoke and glass. It decides nothing. */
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
	struct FDebris
	{
		TWeakObjectPtr<AGeometryCollectionActor> Pieces;
		double Age = 0.0;
		bool bSinking = false;
	};
	struct FSmoke
	{
		TWeakObjectPtr<const ADestructibleBuilding> Building;
		FVector Place;
		double Next = 0.0;
	};

	void React(const FCityEvent& Event);
	void Mark(const ADestructibleBuilding& Building);
	void Unmark(const ADestructibleBuilding& Building);
	void Scatter(const ADestructibleBuilding& Building);
	void RattleWindows();

	UPROPERTY()
	TObjectPtr<const UCityData> Data;
	UPROPERTY()
	TObjectPtr<UKaijuEffects> Effects;

	TArray<FMark> Marks;
	TArray<FDebris> Debris;
	TArray<FSmoke> Smokes;
	double GlassRest = 0.0;
	FRandomStream Random { 1933 };
};
