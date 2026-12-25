#pragma once

#include "GameFramework/Character.h"
#include "MonsterCharacter.generated.h"

struct FLyingBody;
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
	/** Where every joint of the body is, in the world and in centimetres. Empty before the body has moved. */
	TArray<FVector> GetJoints() const;
	/** Where the visible body really is: lying it is far outside of the space it stands in. */
	FLyingBody GetLying() const;
	/** The tip of its nose in the world, in metres. Only someone with a snout has one that is worth asking for. */
	TOptional<FVector> GetMuzzle() const;

	/** Puts it on top of something that appeared under it. */
	void StandOn(const AActor& Thing);

	double GetHealth() const { return Health; }
	double GetHealthShare() const;
	void Hurt(double Damage) { Health = FMath::Max(0.0, Health - Damage); }
	void Heal(double Points);

	/** 0 to 1. The ultimate needs a full one. */
	double GetUltimate() const { return Ultimate; }
	void SetUltimate(double Share) { Ultimate = FMath::Clamp(Share, 0.0, 1.0); }

	/** Out of health. Whoever runs the match decides whether it gets up again, and with how much. */
	void Fall();
	void Rise(double HealthShare);
	/** Its eyes go out with the last of its health. */
	bool IsEnraged() const { return bEnraged && Health > 0.0; }

	virtual void UnPossessed() override;
	/** Puts it back where it started instead of losing it. */
	virtual void FellOutOfWorld(const UDamageType& DamageType) override;

private:
	void ApplyData(UMonsterData& InData);

	double Health = 0.0;
	double Ultimate = 0.0;
	bool bEnraged = false;
	FTransform Home;

	/** The visible body. It walks, leans and tumbles; the capsule stays upright. */
	UPROPERTY()
	TObjectPtr<UMonsterBodyComponent> Body;

	UPROPERTY()
	TObjectPtr<UMonsterData> Data;
};
