#include "Player/KaijuViewport.h"
#include "Kaiju.h"
#include "AudioDevice.h"
#include "Camera/KaijuCameraManager.h"
#include "EngineGlobals.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/GameInstance.h"
#include "Engine/LocalPlayer.h"
#include "Engine/World.h"
#include "Framework/Application/SlateApplication.h"
#include "Engine/Console.h"
#include "GameFramework/GameUserSettings.h"
#include "GenericPlatform/GenericPlatformInputDeviceMapper.h"
#include "Kismet/GameplayStatics.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/KaijuSession.h"
#include "Player/KaijuInk.h"
#include "Player/KaijuPlayerController.h"
#include "Widgets/SWindow.h"

#if PLATFORM_WINDOWS
#include "Windows/WindowsHWrapper.h"
#endif

namespace
{
	/** A stick or trigger moved further than this is meant. */
	constexpr float Meant = 0.35f;
	/** While loading, the clock of the game loop doesn't run ahead of the world. */
	constexpr float LongestFrame = 0.4f;
	/** Seconds until the curtain is closed, and until it is open */
	constexpr float CurtainCloses = 0.35f;
	constexpr float CurtainOpens = 0.6f;
	/** So many pictures of the closed curtain are surely on the screen, where the last one stands still while a level loads. */
	constexpr int32 SurelySeen = 3;
	/** Held buttons repeat like this on a real controller. */
	constexpr float RepeatAfter = 0.2f;
	constexpr float RepeatEvery = 0.1f;
}

UKaijuViewport::UKaijuViewport() = default;

UKaijuViewport* UKaijuViewport::Of(const UObject* Context)
{
	const UWorld* World = Context ? Context->GetWorld() : nullptr;
	return World ? Cast<UKaijuViewport>(World->GetGameViewport()) : nullptr;
}

void UKaijuViewport::Init(FWorldContext& WorldContext, UGameInstance* OwningGameInstance, bool bCreateNewAudioDevice)
{
	Super::Init(WorldContext, OwningGameInstance, bCreateNewAudioDevice);
	Pads.Start();
	FSlateApplication::Get().OnApplicationActivationStateChanged().AddWeakLambda(this, [this](bool bActive) { bAway = !bActive; });
	OnToggleFullscreen().AddUObject(this, &UKaijuViewport::KeepFullScreen);
	// The engine's own remarks, such as shaders being prepared, don't belong over a fight. KaijuDebug brings them back.
	GAreScreenMessagesEnabled = false;
}

void UKaijuViewport::BeginDestroy()
{
	Pads.Stop();
	FKaijuInk::Forget();
	Super::BeginDestroy();
}

AKaijuPlayerController* UKaijuViewport::GetPlayer(int32 Index) const
{
	const UGameInstance* Game = GetGameInstance();
	const ULocalPlayer* Player = Game ? Game->GetLocalPlayerByIndex(Index) : nullptr;
	return Player ? Cast<AKaijuPlayerController>(Player->PlayerController) : nullptr;
}

bool UKaijuViewport::IsSplit() const
{
	const UGameInstance* Game = GetGameInstance();
	return Game && Game->GetNumLocalPlayers() > 1 && GetCurrentSplitscreenConfiguration() != ESplitScreenType::None;
}

bool UKaijuViewport::IsMenuRepeat(const FInputKeyEventArgs& Args)
{
	const TPair<FInputDeviceId, FKey> Button(Args.InputDevice, Args.Key);
	if (Args.Event == IE_Repeat)
	{
		return Menu.IsOpen() || DownInMenu.Contains(Button);
	}
	DownInMenu.Remove(Button);
	if (Args.Event == IE_Released)
	{
		Menu.Release(Args.Key, Args.InputDevice);
	}
	else if (Menu.IsOpen())
	{
		DownInMenu.Add(Button);
	}
	return false;
}

bool UKaijuViewport::InputKey(const FInputKeyEventArgs& Args)
{
	const bool bConsole = ViewportConsole && ViewportConsole->ConsoleActive();
	if (IsMenuRepeat(Args) && !bConsole)
	{
		// Or the button that says "go on" would start a move in the fight that it leads to.
		return true;
	}
	const bool bDown = Args.Event == IE_Pressed || Args.Event == IE_DoubleClick;
	const bool bPad = Args.Key.IsGamepadKey();
	if (bDown)
	{
		Pads.SetJoining(Menu.GetPage() == EMenuPage::Join);
		Pads.Hear(Args.InputDevice, Args.Key, true);
	}
	if (bPad && Args.Event != IE_Repeat)
	{
		UE_LOG(LogKaiju, Verbose, TEXT("Controller %d %s %s: player %d, menu page %d"), Args.InputDevice.GetId(), bDown ? TEXT("presses") : TEXT("lets go of"), *Args.Key.ToString(), Pads.PlayerOf(Args.InputDevice, Args.Key), (int32)Menu.GetPage());
	}
	const bool bWithSystemKey = Args.Key == EKeys::Enter && FSlateApplication::Get().GetModifierKeys().IsAltDown();
	if (Menu.IsOpen() && !bConsole && !bWithSystemKey)
	{
		if (bDown)
		{
			// The key that opens the console, and function keys, stay the engine's.
			if (!bPad && (Args.Key == EKeys::Tilde || Args.Key.ToString().StartsWith(TEXT("F1")) || Args.Key == EKeys::F9))
			{
				return Super::InputKey(Args);
			}
			Menu.Press(Args.Key, Args.InputDevice);
			return true;
		}
	}
	if (bPad)
	{
		AKaijuPlayerController* Player = GetPlayer(Pads.PlayerOf(Args.InputDevice, Args.Key));
		return Player && Player->InputKey(Args);
	}
	return Super::InputKey(Args);
}

bool UKaijuViewport::InputAxis(const FInputKeyEventArgs& Args)
{
	if (Args.Key.IsGamepadKey())
	{
		Pads.SetJoining(Menu.GetPage() == EMenuPage::Join);
		Pads.Hear(Args.InputDevice, Args.Key, FMath::Abs(Args.AmountDepressed) > Meant);
		AKaijuPlayerController* Player = Menu.IsOpen() ? nullptr : GetPlayer(Pads.PlayerOf(Args.InputDevice, Args.Key));
		return Player && Player->InputKey(Args);
	}
	return Menu.IsOpen() || Super::InputAxis(Args);
}

void UKaijuViewport::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	const float Dt = FMath::Min((float)FApp::GetDeltaTime(), LongestFrame);
	for (int32 I = 0; I < Laters.Num();)
	{
		if ((Laters[I].Seconds -= Dt) <= 0.f)
		{
			// It may add more of them.
			const TUniqueFunction<void()> Now = MoveTemp(Laters[I].What);
			Laters.RemoveAt(I);
			Now();
			continue;
		}
		++I;
	}
	RepeatHeldKeys(Dt);
	for (const TTuple<FKey, float, FInputDeviceId>& Stick : HeldSticks)
	{
		InputAxis(FInputKeyEventArgs(Viewport, Stick.Get<2>(), Stick.Get<0>(), Stick.Get<1>(), Dt, 1, FPlatformTime::Cycles64()));
	}

	const UWorld* Now = GetWorld();
	const UKaijuMatchSubsystem* Match = Now ? Now->GetSubsystem<UKaijuMatchSubsystem>() : nullptr;
	if (Match)
	{
		// Scenes that belong to everyone fill the whole screen.
		const bool bWhole = !Match->IsOwnView();
		if (bWhole != IsSplitscreenForceDisabled())
		{
			SetForceDisableSplitscreen(bWhole);
		}
		const bool bPlaying = Match->GetMatch().Phase == EMatchPhase::Intro || Match->GetMatch().Phase == EMatchPhase::Fight;
		if (bPlaying && !Menu.IsOpen() && Pads.GetMissing() != INDEX_NONE)
		{
			Menu.Open(EMenuPage::PadLost);
		}
		else if (bPlaying && !Menu.IsOpen() && bAway && !GetGameInstance()->GetSubsystem<UKaijuSession>()->AreBots())
		{
			// Nobody is beaten while they answer a message. Only once each time, so that it can never keep anyone from playing.
			bAway = false;
			Menu.Open(EMenuPage::Pause);
		}
	}
	MoveCurtain(FMath::Min(Dt, 0.05f));
	Menu.Tick(Dt);
	Pads.KeepFocus();
	Pads.LookAgain(Dt, Menu.IsOpen());
	if (Menu.IsOpen())
	{
		FVector2D At;
		if (GetMousePosition(At))
		{
			static FVector2D Last = FVector2D::ZeroVector;
			const bool bMoved = !At.Equals(Last, 0.5);
			Last = At;
			Menu.MouseTo(FVector2f(At), bMoved);
			if (bMoved)
			{
				Pads.Hear(IPlatformInputDeviceMapper::Get().GetDefaultInputDevice(), EKeys::Mouse2D, true);
			}
		}
		if (AKaijuPlayerController* Player = GetPlayer(0))
		{
			Player->SetShowMouseCursor(Pads.DeviceOf(0) == EKaijuDevice::Keyboard);
		}
	}
}

void UKaijuViewport::PostRender(UCanvas* Canvas)
{
	Super::PostRender(Canvas);
	const double Now = FApp::GetCurrentTime();
	const float Dt = FMath::Clamp((float)(Now - LastDraw), 0.f, 0.1f);
	LastDraw = Now;
	if (!Canvas || !Canvas->Canvas || Canvas->SizeX < 16 || Canvas->SizeY < 16)
	{
		return;
	}
	// The canvas still has the size of the last player's part of a split screen.
	const FIntPoint Whole = Viewport ? Viewport->GetSizeXY() : FIntPoint(Canvas->SizeX, Canvas->SizeY);
	FKaijuInk Ink(*Canvas->Canvas, Whole.X, Whole.Y);
	UKaijuMatchSubsystem* Match = GetWorld() ? GetWorld()->GetSubsystem<UKaijuMatchSubsystem>() : nullptr;
	if (Match)
	{
		if (const float Black = Match->GetFade(); Black > 0.f)
		{
			Ink.Box(0, 0, Ink.GetWide(), Ink.GetHigh(), KaijuPaint::Fade(FLinearColor::Black, Black));
		}
		if (Menu.GetPage() == EMenuPage::None)
		{
			Overlay.Draw(Ink, *Match, IsSplit(), Dt);
		}
	}
	if (Menu.IsOpen())
	{
		Menu.Draw(Ink, Dt);
	}
	DrawCurtain(Ink);
}

void UKaijuViewport::Leave(TUniqueFunction<void()> Then)
{
	if (!Behind)
	{
		Behind = MoveTemp(Then);
		BlackFrames = 0;
		++Advice;
	}
}

void UKaijuViewport::MoveCurtain(float Dt)
{
	const float Before = Curtain;
	Curtain = FMath::Clamp(Curtain + (Behind ? Dt / CurtainCloses : -Dt / CurtainOpens), 0.f, 1.f);
	if (Curtain != Before)
	{
		SetLoudness();
	}
	if (Behind && Curtain >= 1.f && ++BlackFrames > SurelySeen)
	{
		const TUniqueFunction<void()> Now = MoveTemp(Behind);
		Behind = nullptr;
		Now();
	}
}

void UKaijuViewport::DrawCurtain(FKaijuInk& Ink) const
{
	if (Curtain <= 0.f)
	{
		return;
	}
	Ink.Box(0, 0, Ink.GetWide(), Ink.GetHigh(), KaijuPaint::Fade(FLinearColor::Black, Curtain));
	// Only once nothing else shows through.
	const float Seen = FMath::Clamp((Curtain - 0.85f) / 0.15f, 0.f, 1.f);
	const float X = 130.f, Y = Ink.GetHigh() - 128.f;
	FInkText Style;
	Style.Face = EInkFace::Bold;
	Style.Size = 21.f;
	Style.Spacing = 260;
	Style.Color = KaijuPaint::Fade(KaijuPaint::Fog, Seen);
	Ink.Box(X, Y - 11.f, 34.f, 3.f, KaijuPaint::Fade(KaijuPaint::Ember, Seen));
	Ink.Write(TEXT("LOADING"), X + 52.f, Y, Style);
	Style.Face = EInkFace::Light;
	Style.Size = 27.f;
	Style.Spacing = 0;
	Style.Color = KaijuPaint::Fade(KaijuPaint::Paper, Seen);
	Ink.Write(KaijuControls::AdviceOf(Advice), X, Y + 48.f, Style);
}

void UKaijuViewport::SetLoudness() const
{
	const UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	FAudioDeviceHandle Audio = GetWorld() ? GetWorld()->GetAudioDevice() : FAudioDeviceHandle();
	if (Session && Audio)
	{
		Audio->SetTransientPrimaryVolume(Session->GetSave().Volume * (1.f - Curtain));
	}
}

void UKaijuViewport::SetInMenu(bool bInMenu, bool bPause)
{
	UGameplayStatics::SetGamePaused(GetWorld(), bInMenu && bPause);
	for (int32 I = 0; I < 2; ++I)
	{
		AKaijuPlayerController* Player = GetPlayer(I);
		if (!Player)
		{
			continue;
		}
		Player->LetGo();
		if (I > 0)
		{
			continue;
		}
		Player->SetShowMouseCursor(bInMenu && Pads.DeviceOf(0) == EKaijuDevice::Keyboard);
		if (bInMenu)
		{
			FInputModeGameAndUI Mode;
			Mode.SetHideCursorDuringCapture(false);
			Player->SetInputMode(Mode);
		}
		else
		{
			Player->SetInputMode(FInputModeGameOnly());
		}
	}
}

void UKaijuViewport::SetFullScreen(bool bFull)
{
	UGameUserSettings* Screen = GEngine->GetGameUserSettings();
	if (Screen && bFull != IsFullScreen())
	{
		Screen->SetFullscreenMode(bFull ? EWindowMode::WindowedFullscreen : EWindowMode::Windowed);
		Screen->SetScreenResolution(bFull ? Screen->GetDesktopResolution() : Screen->GetDesktopResolution() * 2 / 3);
		Screen->ApplySettings(false);
	}
	KeepFullScreen(bFull);
}

void UKaijuViewport::KeepFullScreen(bool bFull)
{
	UKaijuSession& Session = *GetGameInstance()->GetSubsystem<UKaijuSession>();
	Session.GetSave().bFullScreen = bFull;
	Session.Store();
	Menu.Refresh();
}

void UKaijuViewport::ShowOwnIcon() const
{
#if PLATFORM_WINDOWS
	const TSharedPtr<SWindow> Mine = GetWindow();
	const TSharedPtr<FGenericWindow> Native = Mine ? Mine->GetNativeWindow() : nullptr;
	const HWND Handle = Native ? (HWND)Native->GetOSWindowHandle() : nullptr;
	const FString File = FPaths::ConvertRelativePathToFull(FPaths::ProjectContentDir() / TEXT("Splash/Kaiju.ico"));
	for (const bool bBig : { true, false })
	{
		const int32 Size = ::GetSystemMetrics(bBig ? SM_CXICON : SM_CXSMICON);
		if (HANDLE Icon = Handle ? ::LoadImageW(nullptr, *File, IMAGE_ICON, Size, Size, LR_LOADFROMFILE) : nullptr)
		{
			::SendMessageW(Handle, WM_SETICON, bBig ? ICON_BIG : ICON_SMALL, (LPARAM)Icon);
		}
	}
#endif
}

void UKaijuViewport::ApplySettings()
{
	const UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	if (Session)
	{
		if (!bScreenSet && !FApp::IsUnattended())
		{
			bScreenSet = true;
			ShowOwnIcon();
			if (Session->GetSave().bFullScreen)
			{
				SetFullScreen(true);
			}
		}
		SetLoudness();
		if (IConsoleVariable* Most = IConsoleManager::Get().FindConsoleVariable(TEXT("r.DynamicRes.MaxScreenPercentage")))
		{
			Most->Set(Session->GetSave().Sharpness * 100.f, ECVF_SetByCode);
		}
		for (int32 I = 0; I < 2; ++I)
		{
			const AKaijuPlayerController* Player = GetPlayer(I);
			if (AKaijuCameraManager* Camera = Player ? Cast<AKaijuCameraManager>(Player->PlayerCameraManager) : nullptr)
			{
				Camera->ShakeShare = Session->GetSave().Shake;
			}
		}
	}
}

void UKaijuViewport::After(float Seconds, TUniqueFunction<void()> What)
{
	Laters.Add({ Seconds, MoveTemp(What) });
}

void UKaijuViewport::Simulate(const FKey& Key, EInputEvent Event, int32 Pad)
{
	const FInputDeviceId Device = Key.IsGamepadKey() ? SimulatedPad(Pad) : IPlatformInputDeviceMapper::Get().GetDefaultInputDevice();
	HeldKeys.RemoveAll([&](const FHeldKey& One) { return One.Key == Key && One.Device == Device; });
	if (Event == IE_Pressed && !Key.IsMouseButton())
	{
		HeldKeys.Add({ Key, Device, RepeatAfter });
	}
	InputKey(FInputKeyEventArgs(Viewport, Device, Key, Event, Event == IE_Released ? 0.f : 1.f, false, FPlatformTime::Cycles64()));
}

void UKaijuViewport::RepeatHeldKeys(float Dt)
{
	for (int32 I = 0; I < HeldKeys.Num(); ++I)
	{
		FHeldKey& One = HeldKeys[I];
		if ((One.Next -= Dt) <= 0.f)
		{
			One.Next += RepeatEvery;
			InputKey(FInputKeyEventArgs(Viewport, One.Device, One.Key, IE_Repeat, 1.f, false, FPlatformTime::Cycles64()));
		}
	}
}

void UKaijuViewport::SimulateMouse(const FVector2D& Counts)
{
	const FInputDeviceId Mouse = IPlatformInputDeviceMapper::Get().GetDefaultInputDevice();
	InputAxis(FInputKeyEventArgs(Viewport, Mouse, EKeys::MouseX, (float)Counts.X, 0.f, 1, FPlatformTime::Cycles64()));
	InputAxis(FInputKeyEventArgs(Viewport, Mouse, EKeys::MouseY, (float)Counts.Y, 0.f, 1, FPlatformTime::Cycles64()));
}

void UKaijuViewport::SimulateCable(bool bIn, int32 Pad)
{
	Pads.OnConnection(bIn ? EInputDeviceConnectionState::Connected : EInputDeviceConnectionState::Disconnected, PLATFORMUSERID_NONE, SimulatedPad(Pad));
}

void UKaijuViewport::SimulateAxis(const FKey& Key, float Value, int32 Pad)
{
	const FInputDeviceId Device = SimulatedPad(Pad);
	HeldSticks.RemoveAll([&](const TTuple<FKey, float, FInputDeviceId>& One) { return One.Get<0>() == Key && One.Get<2>() == Device; });
	if (Value != 0.f)
	{
		HeldSticks.Emplace(Key, Value, Device);
	}
	else
	{
		InputAxis(FInputKeyEventArgs(Viewport, Device, Key, 0.f, 0.f, 1, FPlatformTime::Cycles64()));
	}
}
