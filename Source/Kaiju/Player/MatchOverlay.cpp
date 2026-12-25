#include "Player/MatchOverlay.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Monster/MonsterCharacter.h"
#include "Player/KaijuInk.h"

using namespace KaijuPaint;

namespace
{
	FString NameOf(const AMonsterCharacter* Who)
	{
		return Who && Who->GetData() ? Who->GetData()->DisplayName.ToString().ToUpper() : FString();
	}

	/** Digits in fixed places, so the clock doesn't tremble. */
	void WriteClock(FKaijuInk& Ink, double Seconds, float X, float Y, float Size, const FLinearColor& Color)
	{
		const int32 Whole = FMath::FloorToInt(FMath::Max(0.0, Seconds));
		const TCHAR Digits[] = { TCHAR('0' + FMath::Min(9, Whole / 60)), TEXT(':'), TCHAR('0' + Whole % 60 / 10), TCHAR('0' + Whole % 10) };
		const float Places[] = { -0.86f, -0.4f, 0.06f, 0.64f };
		FInkText Style;
		Style.Face = EInkFace::Bold;
		Style.Size = Size;
		Style.Color = Color;
		Style.Align = EInkAlign::Center;
		Style.Shadow = 0.9f;
		for (int32 I = 0; I < 4; ++I)
		{
			Ink.Write(FStringView(&Digits[I], 1), X + (Places[I] + 0.11f) * Size, Y, Style);
		}
	}
}

void FMatchOverlay::Draw(FKaijuInk& Ink, UKaijuMatchSubsystem& Match, bool bSplit, float Dt)
{
	if (Listening != &Match)
	{
		Listening = &Match;
		Lasts = 0.f;
		// The overlay lives as long as the window, which outlives every level.
		Match.OnMatchEvent.AddRaw(this, &FMatchOverlay::Hear);
	}
	if (Match.GetMatch().Phase == EMatchPhase::Waiting)
	{
		return;
	}
	if (bSplit)
	{
		Ink.Box(Ink.GetWide() * 0.5f - 1.5f, 0.f, 3.f, Ink.GetHigh(), Night);
	}
	if (!Match.IsOwnView() && Match.GetMatch().Phase != EMatchPhase::Fight)
	{
		// Scenes look like scenes.
		const float Bar = 74.f;
		Ink.Box(0, 0, Ink.GetWide(), Bar, FLinearColor::Black);
		Ink.Box(0, Ink.GetHigh() - Bar, Ink.GetWide(), Bar, FLinearColor::Black);
	}
	if (Match.GetMatch().Phase == EMatchPhase::Intro)
	{
		DrawIntro(Ink, Match);
	}
	if (Match.GetMatch().Phase == EMatchPhase::Fight)
	{
		DrawClock(Ink, Match, bSplit);
	}
	DrawWords(Ink, Dt);
}

void FMatchOverlay::Hear(EMatchEvent What, const AMonsterCharacter* Who)
{
	switch (What)
	{
	case EMatchEvent::IntroStarts: Lasts = 0.f; break;
	case EMatchEvent::FightStarts: Announce(TEXT("FIGHT"), FString(), 1.1f, Paper); break;
	case EMatchEvent::StormWarning: Announce(TEXT("STORM WARNING"), TEXT("It will be here at 3:33."), 3.2f, Fog); break;
	case EMatchEvent::FinalFall: Announce(TEXT("FINAL FALL"), TEXT("Whoever goes down now stays down."), 4.f, Flame); break;
	case EMatchEvent::Falls: Announce(NameOf(Who) + TEXT(" FALLS"), TEXT("Not for long."), 2.4f, Paper); break;
	case EMatchEvent::Rises:
	{
		// Both players read this, so "the rival" would be somebody else for each of them.
		const UKaijuMatchSubsystem* Match = Who ? Who->GetWorld()->GetSubsystem<UKaijuMatchSubsystem>() : nullptr;
		Announce(TEXT("ENRAGED"), NameOf(Who) + TEXT(" is back. ") + NameOf(Match ? Match->RivalOf(Who) : nullptr) + TEXT("'s ultimate is ready."), 2.6f, Ember);
		break;
	}
	case EMatchEvent::KnockedOut: Announce(TEXT("K.O."), FString(), 3.4f, Paper); break;
	default: break;
	}
}

void FMatchOverlay::Announce(const FString& InTitle, const FString& InLine, float Seconds, const FLinearColor& Color)
{
	Title = InTitle;
	Line = InLine;
	TitleColor = Color;
	Lasts = Seconds;
	Age = 0.f;
}

void FMatchOverlay::DrawClock(FKaijuInk& Ink, const UKaijuMatchSubsystem& Match, bool bSplit) const
{
	const float X = Ink.GetWide() * 0.5f;
	const FMatchStats& Rules = Match.GetData().Rules;
	const double Clock = Match.GetClock();
	const bool bFinal = Clock >= Rules.FinalFallAt;
	if (bSplit)
	{
		Ink.RoundBox(X - 74.f, 16.f, 148.f, 62.f, 6.f, Fade(Night, 0.85f));
	}
	WriteClock(Ink, Clock, X, 62.f, 42.f, bFinal ? Flame : Paper);
	// The storm, as a thin line that fills until the final fall.
	const float Wide = 128.f;
	const float Share = FMath::Clamp((float)(Clock / Rules.FinalFallAt), 0.f, 1.f);
	Ink.Box(X - Wide * 0.5f, 76.f, Wide, 2.f, Fade(Fog, 0.3f));
	Ink.Box(X - Wide * 0.5f, 76.f, Wide * Share, 2.f, bFinal ? Ember : Fog);
}

void FMatchOverlay::DrawIntro(FKaijuInk& Ink, const UKaijuMatchSubsystem& Match) const
{
	const float W = Ink.GetWide(), H = Ink.GetHigh();
	const double Time = Match.GetMatch().Time;
	if (!Match.IsOwnView())
	{
		// One name for each shot.
		const int32 Who = Match.GetShots().IntroMonster();
		const float In = FMath::Clamp((float)Match.GetShots().IntroShare() * 4.f, 0.f, 1.f);
		FInkText Name;
		Name.Face = EInkFace::Black;
		Name.Size = 118.f;
		Name.Spacing = 60;
		Name.Shadow = 0.8f;
		Name.Color = Fade(Paper, In);
		const float X = 130.f - 30.f * (1.f - In);
		Ink.Write(NameOf(Match.GetMonster((EMonsterKind)Who)), X, H - 190.f, Name);
		Ink.Box(130.f, H - 160.f, 420.f * In, 3.f, Who == 0 ? Flame : Ice);
	}
	const double ToGo = Match.GetData().Rules.IntroTime - Time;
	const int32 Count = FMath::CeilToInt(ToGo);
	if (Count >= 1 && Count <= 3)
	{
		const float Part = 1.f - (float)(ToGo - FMath::FloorToDouble(ToGo));
		const TCHAR Digit = TCHAR('0' + Count);
		FInkText Style;
		Style.Face = EInkFace::Black;
		Style.Size = 150.f;
		Style.Align = EInkAlign::Center;
		Style.Shadow = 0.8f;
		Style.Color = Fade(Paper, FMath::Clamp((1.f - Part) * 3.f, 0.f, 1.f));
		Ink.Write(FStringView(&Digit, 1), W * 0.5f, H * 0.3f, Style);
	}
}

void FMatchOverlay::DrawWords(FKaijuInk& Ink, float Dt)
{
	Age += Dt;
	if (Age >= Lasts)
	{
		return;
	}
	const float In = FMath::InterpEaseOut(0.f, 1.f, FMath::Clamp(Age / 0.22f, 0.f, 1.f), 3.f);
	const float Seen = In * FMath::Clamp((Lasts - Age) / 0.45f, 0.f, 1.f);
	const float X = Ink.GetWide() * 0.5f, Y = Ink.GetHigh() * 0.31f;
	FInkText Big;
	Big.Face = EInkFace::Black;
	Big.Size = Title.Len() < 6 ? 150.f : 92.f;
	Big.Spacing = 120;
	Big.Align = EInkAlign::Center;
	Big.Color = Fade(TitleColor, Seen);
	Big.Shadow = 0.85f;
	const float Half = FMath::Max(260.f, Ink.Measure(Title, Big) * 0.5f + 140.f);
	const float Top = Y - Big.Size * 0.95f, Tall = Big.Size * (Line.IsEmpty() ? 1.2f : 1.25f) + (Line.IsEmpty() ? 0.f : 44.f);
	Ink.Cloud(X - Half - 160.f, Top - 110.f, Half * 2.f + 320.f, Tall + 220.f, Fade(Night, 0.6f * Seen));
	Ink.Write(Title, X, Y, Big);
	if (!Line.IsEmpty())
	{
		Ink.Box(X - 60.f * In, Y + 22.f, 120.f * In, 3.f, Fade(Ember, Seen));
		FInkText Small;
		Small.Size = 27.f;
		Small.Align = EInkAlign::Center;
		Small.Color = Fade(Paper, Seen);
		Small.Shadow = 0.8f;
		Ink.Write(Line, X, Y + 62.f, Small);
	}
}
