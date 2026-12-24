#pragma once

#include "Rules/BuildingRules.h"
#include "Subsystems/WorldSubsystem.h"
#include "KaijuCitySubsystem.generated.h"

class ADestructibleBuilding;
class AMonsterCharacter;
class ARubblePile;
class UCityData;
class UMaterialInterface;
struct FMonsterStrike;

enum class ECityNews : uint8
{
	/** A blow or a body hit it */
	Struck,
	Damaged,
	/** The warning before it falls */
	Groans,
	Topples,
	/** It knocked another one over, or another one holds it, or it broke against a stronger one */
	KnocksOver,
	Held,
	Breaks,
	Lands,
	/** What was left standing is gone too */
	Flattened,
	RubbleUsed
};

/** Something happened to a building. For anything that only shows it: sound, dust, debris, camera, HUD. */
struct FCityEvent
{
	ECityNews What = ECityNews::Struck;
	TWeakObjectPtr<const ADestructibleBuilding> Building;
	/** Metres */
	FVector Place = FVector::ZeroVector;
	FVector2D Direction = FVector2D(1.0, 0.0);
	/** Damage of a blow, otherwise 0 to 1 */
	double Strength = 1.0;
};

DECLARE_MULTICAST_DELEGATE_OneParam(FKaijuCityNews, const FCityEvent&);

/**
 * The only place that decides what happens to buildings: who takes damage, what falls, where, and on whom. Falls run in
 * fixed steps, so the same hits always wreck the city the same way.
 */
UCLASS()
class KAIJU_API UKaijuCitySubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	void Join(ADestructibleBuilding& Building);

	const UCityData& GetData() const { return *Data; }
	const FBuildingToughness& ToughnessOf(const ADestructibleBuilding& Building) const;
	TConstArrayView<TObjectPtr<ADestructibleBuilding>> GetBuildings() const { return Buildings; }
	TConstArrayView<TObjectPtr<ARubblePile>> GetPiles() const { return Piles; }

	/** bRuin brings it down whatever it had left. It never falls on Spared. */
	void Hit(ADestructibleBuilding& Building, const FBuildingHit& Blow, bool bRuin = false, AMonsterCharacter* Spared = nullptr);
	/** Everything a blow reaches besides the rival. */
	void StrikeBuildings(AMonsterCharacter& Attacker, const FMonsterStrike& Strike, double Speed);
	/** Damaged buildings within reach fall away from a place, in metres. */
	int32 ToppleDamaged(const FVector2D& From, double Within, double Push);
	/** Null if there is none this near. Metres. */
	ARubblePile* NearestPile(const FVector2D& To, double Within) const;
	/** Each pile feeds Golem once, and is gone. */
	void UsePile(ARubblePile& Pile);

	/** The same material with a camera fade. */
	UMaterialInterface* SeeThrough(UMaterialInterface* Plain);

	FKaijuCityNews OnNews;

private:
	void Step();
	void StartFall(ADestructibleBuilding& Building, const FBuildingHit& Blow, int32 Chain);
	void Resume(ADestructibleBuilding& Building);
	/** True if the falling one is still falling afterwards. */
	bool Meet(ADestructibleBuilding& Falling, ADestructibleBuilding& Standing);
	void CrushUnder(ADestructibleBuilding& Falling, bool bEverythingBelow);
	/** Down on the street, or broken in the air against something stronger that stands this far ahead. */
	void ComeDown(ADestructibleBuilding& Building, double Ahead);
	void LeavePile(const FVector2D& Where, double Ground, double Scale, FRandomStream& Random);
	void Tell(ECityNews What, const ADestructibleBuilding& Building, const FVector& Place, const FVector2D& Direction, double Strength = 1.0);

	UPROPERTY()
	TObjectPtr<UCityData> Data;
	UPROPERTY()
	TArray<TObjectPtr<ADestructibleBuilding>> Buildings;
	UPROPERTY()
	TArray<TObjectPtr<ARubblePile>> Piles;
	UPROPERTY()
	TMap<TObjectPtr<UMaterialInterface>, TObjectPtr<UMaterialInterface>> Faded;

	double Left = 0.0;
};
