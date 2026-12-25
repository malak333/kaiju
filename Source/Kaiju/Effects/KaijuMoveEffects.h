#pragma once

#include "Rules/FightRules.h"
#include "Subsystems/WorldSubsystem.h"
#include "KaijuMoveEffects.generated.h"

class AMonsterCharacter;
class UKaijuEffects;
class UMaterialInstanceDynamic;
class UPointLightComponent;
class USoundBase;
class UStaticMeshComponent;

/** What the moves look and sound like beyond the blows themselves: dust, rubble, roars, and eyes that burn. It decides nothing. */
UCLASS()
class KAIJU_API UKaijuMoveEffects : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	/** What one monster leaves behind while it goes on with something */
	struct FTrail
	{
		TWeakObjectPtr<const AMonsterCharacter> Monster;
		/** Metres */
		FVector Last = FVector::ZeroVector;
		double Next = 0.0;
		double Heat = 0.0;
		bool bRoared = false;
		TArray<TWeakObjectPtr<UStaticMeshComponent>, TInlineAllocator<2>> Eyes;
		TWeakObjectPtr<UPointLightComponent> Light;
		TWeakObjectPtr<UMaterialInstanceDynamic> Glow;
	};

	void React(const AMonsterCharacter& Monster, EMonsterMove Move, EMoveNews What);
	/** Everything that goes on for as long as a move does */
	void Follow(FTrail& Trail, double Dt);
	void Burn(FTrail& Trail, double Dt);
	void Roar(const AMonsterCharacter& Monster, double Volume);
	void Ring(const FVector& Middle, double Radius, int32 Clouds, double Strength);
	FTrail& TrailOf(const AMonsterCharacter& Monster);

	UPROPERTY()
	TObjectPtr<UKaijuEffects> Effects;
	UPROPERTY()
	TArray<TObjectPtr<USoundBase>> GolemRoars;
	UPROPERTY()
	TArray<TObjectPtr<USoundBase>> FenrirRoars;
	UPROPERTY()
	TArray<TObjectPtr<USoundBase>> Rumbles;

	TArray<FTrail> Trails;
	double Time = 0.0;
};
