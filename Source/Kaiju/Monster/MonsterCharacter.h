#pragma once

#include "GameFramework/Character.h"
#include "MonsterCharacter.generated.h"

class UMonsterBodyComponent;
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
	const UMonsterBodyComponent* GetBody() const { return Body; }
	/** Centimetres */
	FVector GetFeet() const;

	/** Puts it on top of something that appeared under it. */
	void StandOn(const AActor& Thing);

	double GetHealth() const { return Health; }
	void Hurt(double Damage) { Health = FMath::Max(0.0, Health - Damage); }

	virtual void UnPossessed() override;
	/** Puts it back where it started instead of losing it. */
	virtual void FellOutOfWorld(const UDamageType& DamageType) override;

private:
	void ApplyData(UMonsterData& InData);

	double Health = 0.0;
	FTransform Home;

	/** The visible body. It walks, leans and tumbles; the capsule stays upright. */
	UPROPERTY()
	TObjectPtr<UMonsterBodyComponent> Body;

	UPROPERTY()
	TObjectPtr<UMonsterData> Data;
};
