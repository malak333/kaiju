#pragma once

#include "GameFramework/HUD.h"
#include "Player/KaijuControls.h"
#include "KaijuHUD.generated.h"

class AMonsterCharacter;
class FKaijuInk;
class UKaijuMatchSubsystem;
enum class EMoveNews : uint8;
struct FFallDanger;

/** What one player needs in a fight, on that player's part of the screen. What everyone shares is drawn by FMatchOverlay. */
UCLASS()
class KAIJU_API AKaijuHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

	/** A few words about a button that was just pressed. They stay for a moment. */
	void Note(EKaijuControl Button, const TCHAR* Words, const FLinearColor& Color);

	/** The numbers behind the fight, for tuning. The console command KaijuDebug turns them on. */
	bool bShowNumbers = false;

private:
	/** A health bar remembers what was just lost, so that a blow can be read. */
	struct FHealth
	{
		float Shown = 1.f;
		float Recent = 1.f;
		float SinceHit = 10.f;
		float Flash = 0.f;
	};

	void Follow(FHealth& Health, float Share, float Dt) const;
	void DrawHealth(FKaijuInk& Ink, const FHealth& Health, float X, float Y, float Wide, float Tall) const;
	void DrawMine(FKaijuInk& Ink, const AMonsterCharacter& Mine, float Dt);
	void DrawUltimate(FKaijuInk& Ink, const AMonsterCharacter& Mine, float X, float Y, float Wide, float Dt);
	void DrawGears(FKaijuInk& Ink, const AMonsterCharacter& Mine, float X, float Y) const;
	/** Golem's button for healing, while there is rubble to do it with */
	void DrawRebuild(FKaijuInk& Ink, const AMonsterCharacter& Mine, float X, float Y, float Dt);
	void DrawRival(FKaijuInk& Ink, const AMonsterCharacter& Rival, float Dt);
	void DrawWhereRival(FKaijuInk& Ink, const AMonsterCharacter& Mine, const AMonsterCharacter& Rival, const UKaijuMatchSubsystem& Match, float Dt);
	/** Whether at least so much of its body, 0 to 1, is on this player's screen */
	bool IsInPicture(const FKaijuInk& Ink, const AMonsterCharacter& Rival, float Share) const;
	/** Buildings hide it from this player. */
	bool IsCovered(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival) const;
	void DrawDanger(FKaijuInk& Ink, const AMonsterCharacter& Mine);
	void DrawHint(FKaijuInk& Ink, const AMonsterCharacter& Mine, float Dt);
	/** A button that does nothing says why, or it would seem broken. */
	void Explain(EMonsterMove Button, EMoveNews What);
	/** A button and a few words, low in the middle */
	void DrawWords(FKaijuInk& Ink, EKaijuControl Control, const TCHAR* Words, const FLinearColor& Color, float Seen, float Grown) const;
	void DrawReminder(FKaijuInk& Ink, const AMonsterCharacter& Mine, const UKaijuMatchSubsystem& Match) const;
	bool ShowsReminder(const UKaijuMatchSubsystem& Match) const;
	/** The first few fights explain more. */
	bool IsNew() const;
	void DrawNumbers(const AMonsterCharacter& Mine);
	void Write(const FString& Text, float X, float Y);
	EKaijuDevice GetDevice() const;
	/** Where a place in the world is on this player's screen, in design units. False if it is behind the camera. */
	bool ToScreen(const FKaijuInk& Ink, const FVector& Place, FVector2f& Out) const;

	FHealth MyHealth;
	FHealth RivalHealth;
	float UltimateShown = 0.f;
	/** Seconds since it was full */
	float ReadyFor = 0.f;
	bool bReadyTold = false;
	float HintSeen = 0.f;
	bool bCanRebuild = false;
	/** 0 to 1 */
	float RebuildSeen = 0.f;
	/** Seconds it was explained in the middle of the screen */
	float RebuildTold = 0.f;
	bool bRivalInPicture = true;
	/** 0 to 1: how much the arrow to a rival outside the picture shows */
	float Outside = 0.f;
	/** 0 to 1: how much the mark over a hidden rival shows */
	float Covered = 0.f;
	const TCHAR* NoteWords = TEXT("");
	EKaijuControl NoteButton = EKaijuControl::Light;
	FLinearColor NoteColor = FLinearColor::White;
	/** Seconds since the note came up */
	float NoteAge = 10.f;
	FString LastHit;
};
