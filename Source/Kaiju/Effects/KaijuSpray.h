#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "KaijuSpray.generated.h"

class UInstancedStaticMeshComponent;
class UKaijuEffectsData;

/** The harbour thrown up by a foot, a body or a blow. Metres and seconds. */
USTRUCT(BlueprintType)
struct KAIJU_API FWaterBurst
{
	GENERATED_BODY()

	/** Plumes in a ring, and one more in the middle */
	UPROPERTY(EditAnywhere, Category = "Water")
	int32 Plumes = 7;

	UPROPERTY(EditAnywhere, Category = "Water")
	float Height = 11.f;

	/** How far from the middle they stand, and how fast they move on outwards */
	UPROPERTY(EditAnywhere, Category = "Water")
	float Radius = 5.f;

	UPROPERTY(EditAnywhere, Category = "Water")
	float Speed = 4.f;

	/** How wide the foam gets that it leaves, and how long it lasts */
	UPROPERTY(EditAnywhere, Category = "Water")
	float Foam = 30.f;

	UPROPERTY(EditAnywhere, Category = "Water")
	float FoamTime = 7.f;

	UPROPERTY(EditAnywhere, Category = "Water")
	int32 Drops = 50;

	UPROPERTY(EditAnywhere, Category = "Water")
	float DropSize = 0.4f;
};

/** Draws water that climbs and falls back, and the foam it leaves on the surface. It decides nothing. */
UCLASS()
class KAIJU_API UKaijuSpray : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** At is on the surface. Large multiplies its size, and Strength its height. */
	void Rise(const FWaterBurst& Water, const FVector& At, double Large, double Strength, const FVector& Drift);

	/** For tests */
	int32 Count() const { return Sheets.Num(); }

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	/** One plume, or one patch of foam */
	struct FSheet
	{
		FVector At;
		FVector Speed;
		float Wide;
		float High;
		float Age;
		float Life;
		float Thickness;
		float Seed;
		bool bFoam;
	};

	void Draw();

	UPROPERTY()
	TObjectPtr<UKaijuEffectsData> Look;

	UPROPERTY()
	TObjectPtr<UInstancedStaticMeshComponent> Layer;

	TArray<FSheet> Sheets;
	int32 Shown = 0;
	FRandomStream Random { 1609 };
};
