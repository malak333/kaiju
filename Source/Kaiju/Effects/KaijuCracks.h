#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuCracks.generated.h"

class AMonsterCharacter;
class UDecalComponent;
class UKaijuEffects;
class UMaterialInstanceDynamic;

/** Broken asphalt where a blow, a body or a heavy foot came down. It decides nothing. */
UCLASS()
class KAIJU_API UKaijuCracks : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	struct FCrack
	{
		TWeakObjectPtr<UDecalComponent> Decal;
		TWeakObjectPtr<UMaterialInstanceDynamic> Paint;
		double Age = 0.0;
		/** Goes from 1 to 0 once it has to make room */
		double Left = 1.0;
		bool bGoes = false;
		bool bStep = false;
	};
	/** A body that tips over hits the street a moment after it lost its feet. */
	struct FComing
	{
		FVector At;
		double Radius;
		double In;
	};

	/** The street breaks this far around a place. Metres. Footprints have a limit of their own, so they never cost a crater. */
	void Break(const FVector& At, double Radius, bool bStep);
	/** While its shaders load, the engine draws something else instead of a crack: a dark square. So the first one hangs in the empty air before the camera, where it paints nothing. */
	void WarmUp(double Dt);
	UDecalComponent* Paint(UMaterialInterface* Look, const FVector& At, double Radius, double Yaw);

	UPROPERTY()
	TObjectPtr<UKaijuEffects> Effects;

	TArray<FCrack> Cracks;
	TArray<FComing> Coming;
	TWeakObjectPtr<UDecalComponent> First;
	double WarmTime = 1.0;
	int32 Made = 0;
	int32 Last = 0;
	FRandomStream Random { 811 };
};
