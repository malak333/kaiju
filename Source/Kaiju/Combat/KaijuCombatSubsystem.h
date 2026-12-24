#pragma once

#include "Rules/FightRules.h"
#include "Subsystems/WorldSubsystem.h"
#include "KaijuCombatSubsystem.generated.h"

class AMonsterCharacter;

/** Something that landed, for anything that only shows it: sound, dust, camera, HUD. */
struct FKaijuHitEvent
{
	TWeakObjectPtr<const AMonsterCharacter> Attacker;
	TWeakObjectPtr<const AMonsterCharacter> Victim;
	FStrikeOutcome Outcome;
	/** A crash into something solid has no attacker. */
	bool bCrash = false;
	/** Neither has a building that fell on it. */
	bool bCrushed = false;
	/** Which move of the attacker's it was */
	EMonsterMove Move = EMonsterMove::Light;
};

DECLARE_MULTICAST_DELEGATE_OneParam(FKaijuHit, const FKaijuHitEvent&);
DECLARE_MULTICAST_DELEGATE_TwoParams(FKaijuWave, const FVector& /*Origin, cm*/, double /*Radius, m*/);
DECLARE_MULTICAST_DELEGATE_ThreeParams(FKaijuMove, const AMonsterCharacter& /*Who*/, EMonsterMove, EMoveNews);

/**
 * The only place where hits happen. It runs once per frame after both monsters have moved, looks at everyone first and only
 * then applies anything, so two blows at the same moment always trade.
 */
UCLASS()
class KAIJU_API UKaijuCombatSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** Watches a monster for crashes. Called when it spawns. */
	void Join(AMonsterCharacter& Monster);

	/** A building came down on a monster. Direction is where the building fell. */
	void Crush(AMonsterCharacter& Monster, double Damage, const FVector2D& Direction);

	FKaijuHit OnHit;
	FKaijuWave OnWave;
	/** Everything any monster's moves have to say: begun, thrown, dodged, refused */
	FKaijuMove OnMove;

private:
	struct FGrab
	{
		AMonsterCharacter* Attacker;
		AMonsterCharacter* Victim;
	};

	/** A ring that runs along the street and throws cars up as it passes. It never hurts anyone. */
	struct FWave
	{
		FVector Origin;
		double Radius;
		double Lift;
		double Time = 0.0;
		TArray<TWeakObjectPtr<UPrimitiveComponent>> Ahead;
	};

	/** Damage, and what it adds to both ultimates. Attacker is null for walls and buildings. */
	void Deal(AMonsterCharacter* Attacker, AMonsterCharacter& Victim, double Damage);
	/** Hands that closed on someone in this moment, once every blow of the moment has counted */
	void ApplyGrabs(TConstArrayView<FGrab> Grabs);
	/** Follows everyone who holds a rival: throws it, or lets go of it if either of them can't go on. */
	void RunGrips(TConstArrayView<AMonsterCharacter*> Monsters);
	void Throw(AMonsterCharacter& Attacker, AMonsterCharacter& Victim);

	/** Two bodies never stand inside each other. The heavier one gives way less. */
	void KeepApart(TConstArrayView<AMonsterCharacter*> Monsters, double Dt);
	void StartWave(const AMonsterCharacter& Monster, const FMonsterStrike& Strike, double Force);
	void RunWaves(double Dt);
	void CrackStreet(const FVector& Origin, double Radius);

	TArray<FWave> Waves;
	TArray<TWeakObjectPtr<AActor>> Cracks;
	int32 NextSeed = 1;
};
