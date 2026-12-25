#pragma once

#include "CoreMinimal.h"
#include "Rules/MatchRules.h"

class AMonsterCharacter;
class FKaijuInk;
class UKaijuMatchSubsystem;
enum class EMonsterKind : uint8;

/** What a match shows to everyone at once: the clock, names in the intro, the count, and the few big words. */
class KAIJU_API FMatchOverlay
{
public:
	void Draw(FKaijuInk& Ink, UKaijuMatchSubsystem& Match, bool bSplit, float Dt);

private:
	void Hear(EMatchEvent What, const AMonsterCharacter* Who);
	void Announce(const FString& InTitle, const FString& InLine, float Seconds, const FLinearColor& Color);
	void DrawClock(FKaijuInk& Ink, const UKaijuMatchSubsystem& Match, bool bSplit) const;
	void DrawIntro(FKaijuInk& Ink, const UKaijuMatchSubsystem& Match) const;
	void DrawWords(FKaijuInk& Ink, float Dt);

	TWeakObjectPtr<UKaijuMatchSubsystem> Listening;
	FString Title;
	FString Line;
	FLinearColor TitleColor = FLinearColor::White;
	float Age = 0.f;
	float Lasts = 0.f;
};
