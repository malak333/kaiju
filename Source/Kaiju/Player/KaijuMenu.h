#pragma once

#include "Match/KaijuSave.h"
#include "Player/KaijuControls.h"

class AKaijuGameMode;
class FKaijuInk;
class UKaijuMatchSubsystem;
class UKaijuSession;
class UKaijuViewport;

enum class EMenuPage : uint8 { None, Title, Choose, Join, Controls, Settings, Pause, PadLost, Result };

/**
 * Every screen before, during and after a match: what is on it, what the keys do to it, and how it looks. It is drawn straight
 * onto the screen and works the same with a keyboard, a mouse and any controller.
 */
class KAIJU_API FKaijuMenu
{
public:
	explicit FKaijuMenu(UKaijuViewport& InOwner) : Owner(InOwner) {}

	/** By is the player who asked for it. The menu shows the names of that player's buttons. */
	void Open(EMenuPage InPage, int32 By = 0);
	void Close();
	bool IsOpen() const { return Page != EMenuPage::None; }
	EMenuPage GetPage() const { return Page; }

	/** A key went down. A direction that is held repeats by itself, because every device does that differently. */
	void Press(const FKey& Key, FInputDeviceId Device, bool bRepeat = false);
	void Release(const FKey& Key, FInputDeviceId Device);
	void MouseTo(const FVector2f& Pixels, bool bMoved);
	/** Something that it shows was changed from outside. */
	void Refresh() { Build(); }
	/** Seconds of the player's own time */
	void Tick(float Dt);
	void Draw(FKaijuInk& Ink, float Dt);

private:
	enum class EItem : uint8
	{
		Fight, Controls, Settings, Quit, Continue, Restart, Change, Again, Back,
		Monster, Opponent, Level, Shown,
		Invert, LookSpeed, Volume, Shake, Vibration, FullScreen, Sharpness, Detail
	};

	struct FItem
	{
		EItem What = EItem::Back;
		const TCHAR* Label = TEXT("");
		/** Side by side, one of them chosen */
		TArray<const TCHAR*, TInlineAllocator<4>> Options;
		int32 Chosen = 0;
		/** 0 to 1 on a line, or no line at all */
		float Slide = -1.f;
		FString Value;
		/** Where it was drawn, in design units, for the mouse */
		FBox2f Area = FBox2f(ForceInit);
		TArray<FBox2f, TInlineAllocator<4>> OptionAreas;
		/** 0 to 1: how much it shows that it is chosen */
		float Lit = 0.f;
	};

	UKaijuSession& Session() const;
	UKaijuMatchSubsystem* Match() const;
	AKaijuGameMode* Game() const;
	EKaijuDevice Device() const;
	bool CameFrom(EMenuPage Which) const;
	bool IsOverFight() const;
	/** Whether it throws away a fight that isn't over yet */
	bool EndsFight(EItem What) const;

	void Go(EMenuPage To);
	void Back();
	void Build();
	FItem& Add(EItem What, const TCHAR* Label);
	void AddOptions(EItem What, const TCHAR* Label, std::initializer_list<const TCHAR*> Options, int32 Chosen);
	void AddSlide(EItem What, const TCHAR* Label, float Share, const FString& Value);
	void Select(int32 Index);
	/** 0 to 1: where on the line of a slider the mouse is */
	float ShareAtMouse(const FItem& Item) const;
	void Change(int32 Way);
	void Set(EItem What, int32 Option);
	void Slide(EItem What, float Way);
	void Accept();
	void StartFight();
	void ShowChosen() const;

	void DrawItems(FKaijuInk& Ink, float X, float Y, float Width, float Step);
	void DrawTitle(FKaijuInk& Ink);
	void DrawChoose(FKaijuInk& Ink);
	void DrawJoin(FKaijuInk& Ink);
	void DrawControls(FKaijuInk& Ink);
	void DrawPanel(FKaijuInk& Ink, const TCHAR* Heading);
	void DrawPadLost(FKaijuInk& Ink);
	void DrawResult(FKaijuInk& Ink);
	void DrawPrompts(FKaijuInk& Ink, float X);
	/** One hint at the bottom. Returns where the next one starts. */
	float DrawPrompt(FKaijuInk& Ink, EKaijuControl Control, const TCHAR* What, EKaijuDevice Held, float X);
	void DrawHeading(FKaijuInk& Ink, const TCHAR* Small, float X, float Y);

	UKaijuViewport& Owner;
	EMenuPage Page = EMenuPage::None;
	/** Where Back leads, and what was selected there */
	TArray<TPair<EMenuPage, int32>, TInlineAllocator<4>> Before;
	TArray<FItem> Items;
	int32 Selected = 0;
	/** The player who used the menu last */
	int32 User = 0;
	/** What throws a fight away only does so when it is chosen twice. */
	bool bSure = false;
	/** The last key that went down and is still held, and seconds until it counts again */
	FKey HeldKey;
	FInputDeviceId HeldBy = INPUTDEVICEID_NONE;
	float Again = 0.f;
	/** Seconds this page is open */
	float Time = 0.f;
	/** The hints that are shown, and where. They can be clicked. */
	TArray<TPair<EKaijuControl, FBox2f>, TInlineAllocator<2>> Prompts;
	/** The slider that follows the mouse as long as its button is down */
	int32 Dragged = INDEX_NONE;
	FVector2f Mouse = FVector2f(-1.f, -1.f);
	float Scale = 1.f;
	/** The monster the page about the controls shows */
	EMonsterKind Shown = EMonsterKind::Golem;
	bool bWrongPad = false;
	/** Seconds until the fight starts, once the second player has joined */
	float StartsIn = -1.f;
};
