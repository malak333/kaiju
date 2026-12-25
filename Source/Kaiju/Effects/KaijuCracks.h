#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuCracks.generated.h"

class AMonsterCharacter;
class UDecalComponent;
class UKaijuEffects;
class UMaterialInstanceDynamic;
class UStaticMesh;
class UStaticMeshComponent;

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
		/** Pieces of street that stand up in a crater */
		TWeakObjectPtr<UStaticMeshComponent> Slabs;
		double High = 0.0;
		double Age = 0.0;
		/** Goes from 1 to 0 once it has to make room */
		double Left = 1.0;
		bool bGoes = false;
		bool bStep = false;
	};
	/**
	 * The street breaks this far around a place, and slabs of it stand up this high, 1 being all the blow can do. Metres.
	 * Footprints have a limit of their own, so they never cost a crater.
	 */
	void Break(const FVector& At, double Radius, double High, bool bStep);
	/** While its shaders load, the engine draws something else instead of a crack: a dark square. So the first one hangs in the empty air before the camera, where it paints nothing. */
	void WarmUp(double Dt);
	UDecalComponent* Paint(UMaterialInterface* Look, const FVector& At, double Radius, double Yaw);

	UStaticMeshComponent* StandUp(UStaticMesh* Mesh, UDecalComponent& Decal, const FVector& At, double Radius, double Yaw);

	UPROPERTY()
	TObjectPtr<UKaijuEffects> Effects;

	/** The slabs that belong to each picture of a crater: SM_Crack_1 to MI_Crack_1 */
	UPROPERTY()
	TArray<TObjectPtr<UStaticMesh>> Slabs;

	TArray<FCrack> Cracks;
	TWeakObjectPtr<UDecalComponent> First;
	double WarmTime = 1.0;
	int32 Made = 0;
	int32 Last = 0;
	FRandomStream Random { 811 };
};
