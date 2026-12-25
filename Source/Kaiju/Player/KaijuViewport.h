#pragma once

#include "Engine/GameViewportClient.h"
#include "Player/KaijuMenu.h"
#include "Player/KaijuPads.h"
#include "Player/MatchOverlay.h"
#include "KaijuViewport.generated.h"

class AKaijuPlayerController;

/**
 * The window of the game. It sends every device to the player who holds it, and draws what belongs to the whole screen and not
 * to one player: menus, the clock, announcements and the line of a split screen.
 */
UCLASS()
class KAIJU_API UKaijuViewport : public UGameViewportClient
{
	GENERATED_BODY()

public:
	UKaijuViewport();

	virtual void Init(FWorldContext& WorldContext, UGameInstance* OwningGameInstance, bool bCreateNewAudioDevice = true) override;
	virtual void BeginDestroy() override;
	virtual bool InputKey(const FInputKeyEventArgs& EventArgs) override;
	virtual bool InputAxis(const FInputKeyEventArgs& EventArgs) override;
	virtual void Tick(float DeltaTime) override;
	virtual void PostRender(UCanvas* Canvas) override;

	/** Null in anything that isn't the game itself */
	static UKaijuViewport* Of(const UObject* Context);

	FKaijuMenu& GetMenu() { return Menu; }
	FKaijuPads& GetPads() { return Pads; }
	AKaijuPlayerController* GetPlayer(int32 Index) const;
	bool IsSplit() const;

	/** Stops the world and lets go of every button, or lets it go on. */
	void SetInMenu(bool bInMenu, bool bPause);
	/** Shows the volume, shake and so on that the player set. */
	void ApplySettings();
	/** Whether the game has the whole screen now, whoever gave it: the settings, Alt+Enter or the way it was started */
	bool IsFullScreen() const { return Viewport && Viewport->IsFullscreen(); }
	void SetFullScreen(bool bFull);

	/** Picture and sound fade out, then this happens, and whatever it leads to fades in. */
	void Leave(TUniqueFunction<void()> Then);
	bool IsLeaving() const { return (bool)Behind; }

	/** Runs something later, on the clock of the game loop: it goes on in menus and over a level change. */
	void After(float Seconds, TUniqueFunction<void()> What);
	/** Presses or releases a key as if a device had, and repeats it while it is held. Controllers that don't exist are numbered from 0. */
	void Simulate(const FKey& Key, EInputEvent Event, int32 Pad = 0);
	/** Holds a stick in one direction. 0 lets go. */
	void SimulateAxis(const FKey& Key, float Value, int32 Pad = 0);
	/** Moves the mouse by so many of its counts, to the right and up. */
	void SimulateMouse(const FVector2D& Counts);
	/** Pulls or plugs in the cable of a controller that doesn't exist. */
	void SimulateCable(bool bIn, int32 Pad = 0);

private:
	struct FLater
	{
		float Seconds;
		TUniqueFunction<void()> What;
	};
	struct FHeldKey
	{
		FKey Key;
		FInputDeviceId Device;
		/** Seconds until it repeats */
		float Next;
	};

	/** The game runs inside Unreal's program, but shows its own face in the task bar. */
	void ShowOwnIcon() const;
	/** Remembers the whole screen or the window for the next start. */
	void KeepFullScreen(bool bFull);
	/** Whether a button that repeats is still held from a menu, or a menu is open now. Menus repeat in their own rhythm. */
	bool IsMenuRepeat(const FInputKeyEventArgs& Args);
	void RepeatHeldKeys(float Dt);
	void MoveCurtain(float Dt);
	void DrawCurtain(FKaijuInk& Ink) const;
	void SetLoudness() const;
	FInputDeviceId SimulatedPad(int32 Pad) const { return FInputDeviceId::CreateFromInternalId(900 + Pad); }

	FKaijuMenu Menu { *this };
	FKaijuPads Pads;
	FMatchOverlay Overlay;
	TArray<FLater> Laters;
	TArray<TTuple<FKey, float, FInputDeviceId>> HeldSticks;
	TArray<FHeldKey> HeldKeys;
	/** Buttons that went down while a menu was open, until they come up again */
	TArray<TPair<FInputDeviceId, FKey>> DownInMenu;
	/** Another program came to the front, and the fight hasn't been stopped for it yet. */
	bool bAway = false;
	/** Whether the first level has already brought back the whole screen */
	bool bScreenSet = false;
	double LastDraw = 0.0;
	/** 0 to 1: how black the whole screen is between two levels. The first level comes out of the dark, too. */
	float Curtain = 1.f;
	TUniqueFunction<void()> Behind;
	int32 BlackFrames = 0;
	/** Which line of advice there is to read meanwhile */
	int32 Advice = 0;
};
