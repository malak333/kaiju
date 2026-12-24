#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuSky.generated.h"

class UAudioComponent;
class UDirectionalLightComponent;
class UExponentialHeightFogComponent;
class UMaterialInstanceDynamic;
class USkyLightComponent;
class UStaticMeshComponent;

/** The storm that draws in over a fight: the sun goes, the haze thickens, rain and lightning come, and the city falls silent under the wind. */
UCLASS()
class KAIJU_API UKaijuSky : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** 0 is the calm before it, 1 the middle of the storm. It gets there gradually. */
	void SetStorm(double Share) { Wanted = FMath::Clamp(Share, 0.0, 1.0); }
	/** 0 to 1 */
	void SetMusic(double Volume) { Music = FMath::Clamp(Volume, 0.0, 1.0); }

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	UAudioComponent* StartLoop(const TCHAR* Path);
	void Rain(double Strength);
	void Flash(double Dt);

	UPROPERTY()
	TObjectPtr<UDirectionalLightComponent> Sun;
	UPROPERTY()
	TObjectPtr<UDirectionalLightComponent> Lightning;
	UPROPERTY()
	TObjectPtr<USkyLightComponent> Dome;
	UPROPERTY()
	TObjectPtr<UExponentialHeightFogComponent> Haze;
	UPROPERTY()
	TObjectPtr<UAudioComponent> CityLoop;
	UPROPERTY()
	TObjectPtr<UAudioComponent> StormLoop;
	UPROPERTY()
	TObjectPtr<UAudioComponent> MusicLoop;
	/** One curtain of rain for each camera */
	UPROPERTY()
	TArray<TObjectPtr<UStaticMeshComponent>> Curtains;
	UPROPERTY()
	TArray<TObjectPtr<UMaterialInstanceDynamic>> RainPaint;

	UPROPERTY()
	TObjectPtr<UMaterialInstanceDynamic> Clouds;

	double Wanted = 0.0;
	double Storm = 0.0;
	double Music = 0.0;
	double SunAtFirst = 0.0;
	double DomeAtFirst = 0.0;
	double HazeAtFirst = 0.0;
	double NextFlash = 12.0;
	double FlashAge = 10.0;
	double Thunder = -1.0;
	FRandomStream Random { 75 };
};
