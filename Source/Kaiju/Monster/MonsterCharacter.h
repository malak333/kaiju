#pragma once

#include "GameFramework/Character.h"
#include "MonsterCharacter.generated.h"

class UMonsterData;
class UMonsterMovementComponent;

/** Any monster. What makes it Golem or Fenrir is its data. */
UCLASS()
class KAIJU_API AMonsterCharacter : public ACharacter
{
	GENERATED_BODY()

public:
	AMonsterCharacter(const FObjectInitializer& ObjectInitializer);

	/** Spawns a monster standing with its feet at a point. */
	static AMonsterCharacter* SpawnStanding(UWorld& World, UMonsterData& Data, const FVector& Feet, double Yaw);

	const UMonsterData* GetData() const { return Data; }
	UMonsterMovementComponent* GetMonsterMovement() const;
	FVector GetFeet() const;

	double GetHealth() const { return Health; }
	void Hurt(double Damage) { Health = FMath::Max(0.0, Health - Damage); }

	virtual void Tick(float DeltaSeconds) override;
	virtual void UnPossessed() override;
	/** Puts it back where it started instead of losing it. */
	virtual void FellOutOfWorld(const UDamageType& DamageType) override;

private:
	void ApplyData(UMonsterData& InData);
	/** Leans the stand-in boxes, so a blow can be read before there is any animation. */
	FRotator Pose() const;

	double Health = 0.0;
	FTransform Home;

	/** The visible body. It leans and tumbles; the capsule stays upright. */
	UPROPERTY()
	TObjectPtr<USceneComponent> Body;

	UPROPERTY()
	TObjectPtr<UMonsterData> Data;

	UPROPERTY()
	TObjectPtr<UStaticMesh> BoxMesh;

	UPROPERTY()
	TObjectPtr<UMaterialInterface> BoxMaterial;
};
