#pragma once

#include "Bot/BotMap.h"
#include "Bot/BotRules.h"
#include "GameFramework/Controller.h"
#include "KaijuBotController.generated.h"

class AMonsterCharacter;

/**
 * The computer opponent. It has the same stick and buttons as a player and nothing else: KaijuBot::Think decides what to do
 * with them, from what it saw a reaction time ago, and FBotMap finds the way there.
 */
UCLASS()
class KAIJU_API AKaijuBotController : public AController
{
	GENERATED_BODY()

public:
	AKaijuBotController();

	/** Hands a monster to a new bot. */
	static AKaijuBotController* Take(AMonsterCharacter& Monster, EBotLevel Level, int32 Seed);

	virtual void Tick(float DeltaTime) override;

	EBotLevel GetLevel() const { return Level; }
	const FBotMind& GetMind() const { return Mind; }
	const FBotSight& GetSight() const { return Sight; }
	/** Its own plan and place, for the log */
	void Tell() const;
	/** The longest it wanted to go somewhere and didn't get anywhere, in seconds */
	double GetLongestStuck() const { return LongestStuck; }

private:
	void Think();
	void Look(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival);
	void LookAtCity(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival);
	TOptional<FVector2D> FindRunUp(const FVector2D& Rival, double RivalYaw) const;
	/** Whether the way there brings it nearer to the rival than it is, and within reach of the swings */
	bool LeadsPast(const FVector2D& Rival, const FVector2D& To) const;
	void Follow(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival);
	/** Notices that it doesn't get anywhere, and does something about it. */
	void GetFree(const AMonsterCharacter& Mine);
	/** The way with the most room, for someone who doesn't get anywhere */
	FVector2D FindRoom(const AMonsterCharacter& Mine, const FVector2D& Ahead);
	void Push(AMonsterCharacter& Mine, uint8 Buttons);
	AMonsterCharacter* FindRival() const;

	EBotLevel Level = EBotLevel::Normal;
	FBotSkill Skill;
	FBotMind Mind;
	FBotSight Sight;
	FBotOrders Orders;
	FBotMap Map;

	/** What the rival did, one entry for each thought */
	TArray<FBotBody> Seen;
	double Left = 0.0;
	int32 Thoughts = 0;

	/** The way it walks right now, and to where */
	TArray<FVector2D> Way;
	FVector2D WayTo = FVector2D::ZeroVector;
	int32 WayAge = 0;
	FVector2D Stick = FVector2D::ZeroVector;
	uint8 Held = 0;

	FVector2D WasAt = FVector2D::ZeroVector;
	double WasTurned = 0.0;
	double NotMoving = 0.0;
	double LongestStuck = 0.0;
	int32 Tries = 0;
	double FreeingFor = 0.0;
	FVector2D FreeTo = FVector2D::ZeroVector;
	FVector2D LastRoom = FVector2D::ZeroVector;
};
