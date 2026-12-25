#include "Player/KaijuMenu.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "GameFramework/GameUserSettings.h"
#include "Kismet/KismetSystemLibrary.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/KaijuSession.h"
#include "Monster/MonsterCharacter.h"
#include "Player/KaijuGameMode.h"
#include "Player/KaijuInk.h"
#include "Player/KaijuPlayerController.h"
#include "Player/KaijuViewport.h"

using namespace KaijuPaint;

namespace
{
	/** Everything on the left starts here. */
	constexpr float Margin = 130.f;
	constexpr float OptionsFrom = 300.f;
	constexpr float SlideWidth = 240.f;
	constexpr float JoinPause = 1.2f;
	/** A page that opens by itself doesn't listen at once: whoever is still fighting would press it away unseen. */
	constexpr float NotYet = 0.6f;
	/** A held direction moves on after this long, and then this often. */
	constexpr float RepeatAfter = 0.4f;
	constexpr float RepeatEvery = 0.12f;
	/** One step of a slider */
	constexpr float SlideStep = 0.1f;
	constexpr float SlowestLook = 0.3f;
	constexpr float FastestLook = 2.3f;
	constexpr float LeastSharp = 0.5f;

	FInkText Text(EInkFace Face, float Size, const FLinearColor& Color, EInkAlign Align = EInkAlign::Left, int32 Spacing = 0)
	{
		FInkText Style;
		Style.Face = Face;
		Style.Size = Size;
		Style.Color = Color;
		Style.Align = Align;
		Style.Spacing = Spacing;
		return Style;
	}

	/** Dark behind the words on the left, and nothing on the right, where the monsters are. */
	void Shade(FKaijuInk& Ink, float Wide, float Dark)
	{
		// In a few steps along a soft curve: a single straight one ends in an edge that shows against a bright sky.
		constexpr int32 Steps = 8;
		const float Step = Wide * 1.35f / Steps;
		const auto At = [Dark](int32 I) { return Fade(Night, Dark * (1.f - FMath::SmoothStep(0.f, 1.f, (float)I / Steps))); };
		for (int32 I = 0; I < Steps; ++I)
		{
			Ink.Fade(I * Step, 0.f, Step, Ink.GetHigh(), At(I), At(I + 1));
		}
	}


	FString Clock(double Seconds)
	{
		const int32 Whole = FMath::FloorToInt(Seconds);
		return FString::Printf(TEXT("%d:%02d"), Whole / 60, Whole % 60);
	}

	const FLinearColor& ColorOf(EMonsterKind Kind) { return Kind == EMonsterKind::Golem ? Flame : Ice; }
	const TCHAR* NameOf(EMonsterKind Kind) { return Kind == EMonsterKind::Golem ? TEXT("GOLEM") : TEXT("FENRIR"); }
	EMonsterKind OtherOf(EMonsterKind Kind) { return Kind == EMonsterKind::Golem ? EMonsterKind::Fenrir : EMonsterKind::Golem; }
}

UKaijuSession& FKaijuMenu::Session() const { return *Owner.GetGameInstance()->GetSubsystem<UKaijuSession>(); }
UKaijuMatchSubsystem* FKaijuMenu::Match() const { return Owner.GetWorld() ? Owner.GetWorld()->GetSubsystem<UKaijuMatchSubsystem>() : nullptr; }
AKaijuGameMode* FKaijuMenu::Game() const { return Owner.GetWorld() ? Owner.GetWorld()->GetAuthGameMode<AKaijuGameMode>() : nullptr; }
EKaijuDevice FKaijuMenu::Device() const
{
	const FKaijuPads& Pads = Owner.GetPads();
	return Pads.GetMissing() == User ? EKaijuDevice::Keyboard : Pads.DeviceOf(User);
}

bool FKaijuMenu::CameFrom(EMenuPage Which) const
{
	return Before.ContainsByPredicate([Which](const TPair<EMenuPage, int32>& One) { return One.Key == Which; });
}

bool FKaijuMenu::IsOverFight() const
{
	return Page == EMenuPage::Pause || Page == EMenuPage::PadLost || CameFrom(EMenuPage::Pause);
}

bool FKaijuMenu::EndsFight(EItem What) const
{
	return IsOverFight() && (What == EItem::Restart || What == EItem::Change || What == EItem::Quit);
}

void FKaijuMenu::Open(EMenuPage InPage, int32 By)
{
	Before.Reset();
	Page = InPage;
	User = By;
	bSure = false;
	// What was pressed before the menu was there isn't meant for it.
	HeldKey = FKey();
	Time = 0.f;
	StartsIn = -1.f;
	bWrongPad = false;
	Shown = Session().GetChoice().Monster;
	Items.Reset();
	Selected = 0;
	Build();
	Owner.SetInMenu(true, InPage == EMenuPage::Pause || InPage == EMenuPage::PadLost);
	ShowChosen();
}

void FKaijuMenu::Close()
{
	Page = EMenuPage::None;
	Before.Reset();
	Items.Reset();
	Owner.SetInMenu(false, false);
}

void FKaijuMenu::Go(EMenuPage To)
{
	Before.Emplace(Page, Selected);
	Page = To;
	Time = 0.f;
	Selected = 0;
	bSure = false;
	bWrongPad = false;
	StartsIn = -1.f;
	Items.Reset();
	Build();
	ShowChosen();
}

void FKaijuMenu::Back()
{
	UKaijuMatchSubsystem* Now = Match();
	if (Page == EMenuPage::Join)
	{
		Owner.GetPads().ForgetSecond();
	}
	if (Now)
	{
		Now->Play(Now->GetData().MenuBack);
	}
	if (!Before.IsEmpty())
	{
		// Back on what led here.
		const TPair<EMenuPage, int32> Last = Before.Pop();
		Page = Last.Key;
		Selected = Last.Value;
		Time = 0.f;
		StartsIn = -1.f;
		Items.Reset();
		Build();
		ShowChosen();
	}
	else if (Page == EMenuPage::Pause || Page == EMenuPage::PadLost)
	{
		Owner.GetPads().ForgetMissing();
		Close();
	}
	else if (Page == EMenuPage::Choose || Page == EMenuPage::Join)
	{
		Open(Page == EMenuPage::Choose ? EMenuPage::Title : EMenuPage::Choose);
	}
}

void FKaijuMenu::ShowChosen() const
{
	UKaijuMatchSubsystem* Now = Match();
	if (!Now || IsOverFight() || Page == EMenuPage::Result || CameFrom(EMenuPage::Result))
	{
		return;
	}
	const EMatchView Wanted = Page == EMenuPage::Choose || Page == EMenuPage::Join ? (Session().GetChoice().Monster == EMonsterKind::Golem ? EMatchView::Golem : EMatchView::Fenrir) : EMatchView::Title;
	if (Now->GetShots().GetView() != Wanted)
	{
		Now->Show(Wanted);
	}
}

FKaijuMenu::FItem& FKaijuMenu::Add(EItem What, const TCHAR* Label)
{
	FItem& Item = Items.AddDefaulted_GetRef();
	Item.What = What;
	Item.Label = Label;
	return Item;
}

void FKaijuMenu::AddOptions(EItem What, const TCHAR* Label, std::initializer_list<const TCHAR*> Options, int32 Chosen)
{
	FItem& Item = Add(What, Label);
	Item.Options = Options;
	Item.Chosen = FMath::Clamp(Chosen, 0, Item.Options.Num() - 1);
	Item.OptionAreas.Init(FBox2f(ForceInit), Item.Options.Num());
}

void FKaijuMenu::AddSlide(EItem What, const TCHAR* Label, float Share, const FString& Value)
{
	FItem& Item = Add(What, Label);
	Item.Slide = FMath::Clamp(Share, 0.f, 1.f);
	Item.Value = Value;
}

void FKaijuMenu::Build()
{
	// On a new page there are none.
	const TArray<FItem> Old = MoveTemp(Items);
	Items.Reset();
	const FKaijuChoice& Choice = Session().GetChoice();
	const UKaijuSave& Save = Session().GetSave();
	const auto Percent = [](float Share) { return FString::Printf(TEXT("%d"), FMath::RoundToInt(Share * 100.f)); };
	switch (Page)
	{
	case EMenuPage::Title:
		Add(EItem::Fight, TEXT("FIGHT"));
		Add(EItem::Controls, TEXT("CONTROLS"));
		Add(EItem::Settings, TEXT("SETTINGS"));
		Add(EItem::Quit, TEXT("QUIT"));
		break;
	case EMenuPage::Choose:
		AddOptions(EItem::Monster, TEXT("YOUR MONSTER"), { TEXT("GOLEM"), TEXT("FENRIR") }, (int32)Choice.Monster);
		AddOptions(EItem::Opponent, TEXT("OPPONENT"), { TEXT("Computer"), TEXT("Second player") }, (int32)Choice.Opponent);
		if (Choice.Opponent == EKaijuOpponent::Computer)
		{
			AddOptions(EItem::Level, TEXT("DIFFICULTY"), { TEXT("Easy"), TEXT("Normal"), TEXT("Hard") }, (int32)Choice.Level);
		}
		Add(EItem::Fight, TEXT("FIGHT"));
		break;
	case EMenuPage::Pause:
		Add(EItem::Continue, TEXT("CONTINUE"));
		Add(EItem::Controls, TEXT("CONTROLS"));
		Add(EItem::Settings, TEXT("SETTINGS"));
		Add(EItem::Restart, TEXT("RESTART"));
		Add(EItem::Change, TEXT("CHANGE MONSTERS"));
		Add(EItem::Quit, TEXT("QUIT"));
		break;
	case EMenuPage::PadLost:
		Add(EItem::Continue, TEXT("CONTINUE"));
		Add(EItem::Change, TEXT("CHANGE MONSTERS"));
		break;
	case EMenuPage::Result:
		Add(EItem::Again, TEXT("AGAIN"));
		Add(EItem::Change, TEXT("CHANGE MONSTERS"));
		Add(EItem::Quit, TEXT("QUIT"));
		break;
	case EMenuPage::Controls:
		AddOptions(EItem::Shown, TEXT(""), { NameOf(EMonsterKind::Golem), NameOf(EMonsterKind::Fenrir) }, (int32)Shown);
		break;
	case EMenuPage::Settings:
	{
		AddOptions(EItem::Invert, TEXT("LOOK UP AND DOWN"), { TEXT("Normal"), TEXT("Inverted") }, Save.bInvertLook ? 1 : 0);
		AddSlide(EItem::LookSpeed, TEXT("LOOK SPEED"), (Save.LookSpeed - SlowestLook) / (FastestLook - SlowestLook), Percent(Save.LookSpeed));
		AddSlide(EItem::Volume, TEXT("VOLUME"), Save.Volume, Percent(Save.Volume));
		AddSlide(EItem::Shake, TEXT("SCREEN SHAKE"), Save.Shake, Percent(Save.Shake));
		AddOptions(EItem::Vibration, TEXT("VIBRATION"), { TEXT("Off"), TEXT("On") }, Save.bVibration ? 1 : 0);
		if (UGameUserSettings* Screen = GEngine->GetGameUserSettings())
		{
			AddOptions(EItem::FullScreen, TEXT("FULL SCREEN"), { TEXT("Off"), TEXT("On") }, Screen->GetFullscreenMode() == EWindowMode::Windowed ? 0 : 1);
			AddSlide(EItem::Sharpness, TEXT("SHARPNESS"), (Save.Sharpness - LeastSharp) / (1.f - LeastSharp), Percent(Save.Sharpness));
			AddOptions(EItem::Detail, TEXT("DETAIL"), { TEXT("Low"), TEXT("Medium"), TEXT("High"), TEXT("Epic") }, Screen->GetOverallScalabilityLevel() < 0 ? 3 : Screen->GetOverallScalabilityLevel());
		}
		Add(EItem::Back, TEXT("BACK"));
		break;
	}
	default:
		break;
	}
	for (int32 I = 0; I < Items.Num() && I < Old.Num(); ++I)
	{
		Items[I].Lit = Old[I].Lit;
		// The mouse may ask before it is drawn again.
		Items[I].Area = Old[I].Area;
	}
	Selected = FMath::Clamp(Selected, 0, FMath::Max(0, Items.Num() - 1));
	if (bSure && Items.IsValidIndex(Selected))
	{
		const EItem What = Items[Selected].What;
		Items[Selected].Label = What == EItem::Quit ? TEXT("QUIT THE GAME?") : What == EItem::Restart ? TEXT("RESTART THIS FIGHT?") : TEXT("LEAVE THIS FIGHT?");
	}
}

void FKaijuMenu::Select(int32 Index)
{
	if (Items.IsValidIndex(Index) && Index != Selected)
	{
		Selected = Index;
		if (bSure)
		{
			bSure = false;
			Build();
		}
		if (UKaijuMatchSubsystem* Now = Match())
		{
			Now->Play(Now->GetData().MenuMove);
		}
	}
}

float FKaijuMenu::ShareAtMouse(const FItem& Item) const
{
	return (Mouse.X / Scale - Item.Area.Max.X + SlideWidth + 70.f) / SlideWidth;
}

void FKaijuMenu::Change(int32 Way)
{
	if (!Items.IsValidIndex(Selected))
	{
		return;
	}
	const FItem& Item = Items[Selected];
	if (Item.Slide >= 0.f)
	{
		Slide(Item.What, Item.Slide + Way * SlideStep);
	}
	else if (!Item.Options.IsEmpty())
	{
		Set(Item.What, FMath::Clamp(Item.Chosen + Way, 0, Item.Options.Num() - 1));
	}
}

void FKaijuMenu::Set(EItem What, int32 Option)
{
	FKaijuChoice& Choice = Session().ChangeChoice();
	UKaijuSave& Save = Session().GetSave();
	UGameUserSettings* Screen = GEngine->GetGameUserSettings();
	switch (What)
	{
	case EItem::Monster: Choice.Monster = (EMonsterKind)Option; ShowChosen(); break;
	case EItem::Opponent: Choice.Opponent = (EKaijuOpponent)Option; break;
	case EItem::Level: Choice.Level = (EBotLevel)Option; break;
	case EItem::Shown: Shown = (EMonsterKind)Option; break;
	case EItem::Invert: Save.bInvertLook = Option == 1; break;
	case EItem::Vibration: Save.bVibration = Option == 1; break;
	case EItem::FullScreen:
		Screen->SetFullscreenMode(Option == 1 ? EWindowMode::WindowedFullscreen : EWindowMode::Windowed);
		Screen->SetScreenResolution(Option == 1 ? Screen->GetDesktopResolution() : Screen->GetDesktopResolution() * 2 / 3);
		Screen->ApplySettings(false);
		break;
	case EItem::Detail:
		Screen->SetOverallScalabilityLevel(Option);
		Screen->ApplySettings(false);
		break;
	default: break;
	}
	Session().Store();
	Build();
	if (UKaijuMatchSubsystem* Now = Match())
	{
		Now->Play(Now->GetData().MenuMove);
	}
}

void FKaijuMenu::Slide(EItem What, float To)
{
	To = FMath::Clamp(FMath::RoundToFloat(To / 0.05f) * 0.05f, 0.f, 1.f);
	const FItem* Item = Items.FindByPredicate([What](const FItem& One) { return One.What == What; });
	if (Item && FMath::IsNearlyEqual(Item->Slide, To, 0.001f))
	{
		return;
	}
	UKaijuSave& Save = Session().GetSave();
	switch (What)
	{
	case EItem::LookSpeed: Save.LookSpeed = FMath::Lerp(SlowestLook, FastestLook, To); break;
	case EItem::Volume: Save.Volume = To; break;
	case EItem::Shake: Save.Shake = To; break;
	case EItem::Sharpness: Save.Sharpness = FMath::Lerp(LeastSharp, 1.f, To); break;
	default: break;
	}
	Owner.ApplySettings();
	Session().Store();
	Build();
	if (UKaijuMatchSubsystem* Now = Match())
	{
		Now->Play(Now->GetData().MenuMove);
	}
}

void FKaijuMenu::Accept()
{
	if (!Items.IsValidIndex(Selected))
	{
		return;
	}
	UKaijuMatchSubsystem* Now = Match();
	if (Now)
	{
		Now->Play(Now->GetData().MenuChoose);
	}
	const FItem& Item = Items[Selected];
	if (!Item.Options.IsEmpty())
	{
		// On a list of choices the button takes the next one, and on the monsters it moves on.
		if (Item.What == EItem::Monster)
		{
			Selected = Items.Num() - 1;
		}
		else
		{
			Set(Item.What, (Item.Chosen + 1) % Item.Options.Num());
		}
		return;
	}
	if (EndsFight(Item.What) && !bSure)
	{
		bSure = true;
		Build();
		return;
	}
	switch (Item.What)
	{
	case EItem::Fight:
		if (Page == EMenuPage::Title)
		{
			Go(EMenuPage::Choose);
		}
		else if (Session().GetChoice().Opponent == EKaijuOpponent::SecondPlayer && !Owner.GetPads().HasSecond())
		{
			Go(EMenuPage::Join);
		}
		else
		{
			StartFight();
		}
		break;
	case EItem::Controls: Go(EMenuPage::Controls); break;
	case EItem::Settings: Go(EMenuPage::Settings); break;
	case EItem::Continue: Owner.GetPads().ForgetMissing(); Close(); break;
	case EItem::Again:
	case EItem::Restart:
		Owner.Leave([this]
		{
			Close();
			Session().FightAgain();
		});
		break;
	case EItem::Change:
		Owner.Leave([this]
		{
			// Who plays, and with which controller, is asked again.
			Owner.GetPads().ForgetSecond();
			Close();
			Session().ChooseAgain();
		});
		break;
	case EItem::Back: Back(); break;
	case EItem::Quit: UKismetSystemLibrary::QuitGame(Owner.GetWorld(), Owner.GetPlayer(0), EQuitPreference::Quit, false); break;
	default: break;
	}
}

void FKaijuMenu::StartFight()
{
	Session().Store();
	Close();
	if (AKaijuGameMode* Mode = Game())
	{
		Mode->StartFight();
	}
}

void FKaijuMenu::Press(const FKey& Key, FInputDeviceId Pressing, bool bRepeat)
{
	if (!bRepeat)
	{
		HeldKey = Key;
		HeldBy = Pressing;
		Again = RepeatAfter;
	}
	if (Owner.IsLeaving() || (Time < NotYet && (Page == EMenuPage::Result || Page == EMenuPage::PadLost)))
	{
		return;
	}
	FKaijuPads& Pads = Owner.GetPads();
	User = Pads.PlayerOf(Pressing, Key);
	const bool bPadKey = Key.IsGamepadKey();
	const bool bStick = Key == EKeys::Gamepad_LeftStick_Up || Key == EKeys::Gamepad_LeftStick_Down || Key == EKeys::Gamepad_LeftStick_Left || Key == EKeys::Gamepad_LeftStick_Right
		|| Key == EKeys::Gamepad_RightStick_Up || Key == EKeys::Gamepad_RightStick_Down || Key == EKeys::Gamepad_RightStick_Left || Key == EKeys::Gamepad_RightStick_Right;

	const bool bBack = Key == EKeys::Escape || Key == EKeys::BackSpace || Key == EKeys::Gamepad_FaceButton_Right;
	// Any button joins, except the first player's own way back.
	if (Page == EMenuPage::Join && bPadKey && !bStick && !bRepeat && !(bBack && Pads.IsFirst(Pressing)))
	{
		if (StartsIn < 0.f)
		{
			bWrongPad = !Pads.Join(Pressing);
			StartsIn = bWrongPad ? -1.f : JoinPause;
		}
		return;
	}
	if (Page == EMenuPage::PadLost && bPadKey && !bStick && !bRepeat && Pads.GetMissing() == 1 && !Pads.IsFirst(Pressing))
	{
		// Another controller can take the place of the lost one. The first player keeps theirs.
		Pads.Join(Pressing);
	}

	if (Key == EKeys::Up || Key == EKeys::W || Key == EKeys::Gamepad_DPad_Up || Key == EKeys::Gamepad_LeftStick_Up)
	{
		Select(Selected > 0 ? Selected - 1 : bRepeat ? 0 : Items.Num() - 1);
	}
	else if (Key == EKeys::Down || Key == EKeys::S || Key == EKeys::Gamepad_DPad_Down || Key == EKeys::Gamepad_LeftStick_Down)
	{
		Select(Selected + 1 < Items.Num() ? Selected + 1 : bRepeat ? Selected : 0);
	}
	else if (Key == EKeys::Left || Key == EKeys::A || Key == EKeys::Gamepad_DPad_Left || Key == EKeys::Gamepad_LeftStick_Left)
	{
		Change(-1);
	}
	else if (Key == EKeys::Right || Key == EKeys::D || Key == EKeys::Gamepad_DPad_Right || Key == EKeys::Gamepad_LeftStick_Right)
	{
		Change(1);
	}
	else if (bRepeat)
	{
		return;
	}
	else if (bBack)
	{
		Back();
	}
	else if (Key == EKeys::P || Key == EKeys::Gamepad_Special_Right)
	{
		// Start goes on, wherever that leads.
		if (Page == EMenuPage::Pause || Page == EMenuPage::PadLost)
		{
			Pads.ForgetMissing();
			Close();
		}
		else if (Page == EMenuPage::Title || Page == EMenuPage::Choose)
		{
			Selected = Page == EMenuPage::Title ? 0 : Items.Num() - 1;
			Accept();
		}
	}
	else if (Key == EKeys::Enter || Key == EKeys::SpaceBar || Key == EKeys::Gamepad_FaceButton_Bottom)
	{
		Accept();
	}
	else if (Key == EKeys::LeftMouseButton)
	{
		Dragged = INDEX_NONE;
		for (const TPair<EKaijuControl, FBox2f>& One : Prompts)
		{
			if (One.Value.IsInside(Mouse / Scale))
			{
				One.Key == EKaijuControl::Back ? Back() : Accept();
				return;
			}
		}
		for (int32 I = 0; I < Items.Num(); ++I)
		{
			const FItem& Item = Items[I];
			if (!Item.Area.IsInside(Mouse / Scale))
			{
				continue;
			}
			bSure &= Selected == I;
			Selected = I;
			if (Item.Slide >= 0.f)
			{
				// A click on the name only selects it.
				if (const float At = ShareAtMouse(Item); At > -0.08f)
				{
					Dragged = I;
					Slide(Item.What, At);
				}
				return;
			}
			for (int32 J = 0; J < Item.OptionAreas.Num(); ++J)
			{
				if (Item.OptionAreas[J].IsInside(Mouse / Scale))
				{
					Set(Item.What, J);
					return;
				}
			}
			if (Item.Options.IsEmpty())
			{
				Accept();
			}
			return;
		}
	}
	else if (Key == EKeys::RightMouseButton)
	{
		Back();
	}
}

void FKaijuMenu::Release(const FKey& Key, FInputDeviceId Device)
{
	if (Key == HeldKey && Device == HeldBy)
	{
		HeldKey = FKey();
	}
}

void FKaijuMenu::Tick(float Dt)
{
	if (!IsOpen())
	{
		return;
	}
	Time += Dt;
	if (StartsIn > 0.f && (StartsIn -= Dt) <= 0.f)
	{
		StartFight();
		return;
	}
	if (HeldKey.IsValid() && (Again -= Dt) <= 0.f)
	{
		Again = RepeatEvery;
		Press(HeldKey, HeldBy, true);
	}
}

void FKaijuMenu::MouseTo(const FVector2f& Pixels, bool bMoved)
{
	Mouse = Pixels;
	if (!bMoved || Owner.IsLeaving())
	{
		return;
	}
	User = 0;
	if (HeldKey == EKeys::LeftMouseButton && Items.IsValidIndex(Dragged) && Items[Dragged].Slide >= 0.f)
	{
		Slide(Items[Dragged].What, ShareAtMouse(Items[Dragged]));
		return;
	}
	for (int32 I = 0; I < Items.Num(); ++I)
	{
		if (Items[I].Area.IsInside(Mouse / Scale))
		{
			Select(I);
		}
	}
}

void FKaijuMenu::Draw(FKaijuInk& Ink, float Dt)
{
	Scale = Ink.GetScale();
	Prompts.Reset();
	for (int32 I = 0; I < Items.Num(); ++I)
	{
		Items[I].Lit = FMath::FInterpTo(Items[I].Lit, I == Selected ? 1.f : 0.f, Dt, 14.f);
	}
	if (IsOverFight() || CameFrom(EMenuPage::Result))
	{
		Ink.Box(0, 0, Ink.GetWide(), Ink.GetHigh(), Fade(Night, 0.62f));
	}
	switch (Page)
	{
	case EMenuPage::Title: DrawTitle(Ink); break;
	case EMenuPage::Choose: DrawChoose(Ink); break;
	case EMenuPage::Join: DrawJoin(Ink); break;
	case EMenuPage::Controls: DrawControls(Ink); break;
	case EMenuPage::Settings: DrawPanel(Ink, TEXT("SETTINGS")); break;
	case EMenuPage::Pause: DrawPanel(Ink, TEXT("PAUSED")); break;
	case EMenuPage::PadLost: DrawPadLost(Ink); break;
	case EMenuPage::Result: DrawResult(Ink); break;
	default: break;
	}
}

void FKaijuMenu::DrawHeading(FKaijuInk& Ink, const TCHAR* Small, float X, float Y)
{
	Ink.Box(X, Y - 11.f, 34.f, 3.f, Ember);
	Ink.Write(Small, X + 52.f, Y, Text(EInkFace::Bold, 21.f, Fog, EInkAlign::Left, 260));
}

void FKaijuMenu::DrawItems(FKaijuInk& Ink, float X, float Y, float Width, float Step)
{
	for (int32 I = 0; I < Items.Num(); ++I, Y += Step)
	{
		FItem& Item = Items[I];
		const float Appears = FMath::Clamp((Time - 0.05f * I) * 5.f, 0.f, 1.f);
		const FLinearColor Color = Fade(FMath::Lerp(Fog, Paper, Item.Lit), Appears * FMath::Lerp(0.72f, 1.f, Item.Lit));
		Item.Area = FBox2f(FVector2f(X - 30.f, Y - Step * 0.68f), FVector2f(X + Width, Y + Step * 0.32f));
		Ink.Fade(X - 30.f, Y - Step * 0.66f, Width * 0.9f, Step * 0.94f, Fade(Ember, 0.2f * Item.Lit * Appears), Fade(Ember, 0.f));
		Ink.Box(X - 30.f, Y - Step * 0.66f, 4.f, Step * 0.94f, Fade(Ember, Item.Lit * Appears));
		Ink.Write(Item.Label, X, Y, Text(Item.Options.IsEmpty() && Item.Slide < 0.f ? EInkFace::Bold : EInkFace::Regular, Item.Options.IsEmpty() && Item.Slide < 0.f ? 29.f : 23.f, Color, EInkAlign::Left, 110));

		float At = X + OptionsFrom;
		for (int32 J = 0; J < Item.Options.Num(); ++J)
		{
			const bool bChosen = J == Item.Chosen;
			const float Wide = Ink.Write(Item.Options[J], At, Y, Text(bChosen ? EInkFace::Bold : EInkFace::Regular, 25.f, Fade(bChosen ? Paper : Fog, bChosen ? Appears : Appears * 0.7f)));
			if (bChosen)
			{
				Ink.Box(At, Y + 9.f, Wide, 3.f, Fade(Ember, Appears));
			}
			Item.OptionAreas[J] = FBox2f(FVector2f(At - 16.f, Y - Step * 0.68f), FVector2f(At + Wide + 16.f, Y + Step * 0.32f));
			At += Wide + 38.f;
		}
		if (Item.Slide >= 0.f)
		{
			const float Middle = Y - 8.f;
			// The mouse finds the line from the right edge of the row.
			At = X + Width - SlideWidth - 70.f;
			Ink.Box(At, Middle - 1.f, SlideWidth, 2.f, Fade(Steel, 0.6f * Appears));
			Ink.Box(At, Middle - 2.f, SlideWidth * Item.Slide, 4.f, Fade(Ember, Appears));
			Ink.Disc(FVector2f(At + SlideWidth * Item.Slide, Middle), 8.f, Fade(Paper, Appears));
			Ink.Write(Item.Value, At + SlideWidth + 66.f, Y, Text(EInkFace::Regular, 22.f, Color, EInkAlign::Right));
		}
	}
}

void FKaijuMenu::DrawPrompts(FKaijuInk& Ink, float X)
{
	if (Page != EMenuPage::Controls)
	{
		X = DrawPrompt(Ink, EKaijuControl::Accept, TEXT("Select"), Device(), X);
	}
	if (Page != EMenuPage::Title && Page != EMenuPage::Result)
	{
		DrawPrompt(Ink, EKaijuControl::Back, Page == EMenuPage::Pause ? TEXT("Continue") : TEXT("Back"), Device(), X);
	}
}

float FKaijuMenu::DrawPrompt(FKaijuInk& Ink, EKaijuControl Control, const TCHAR* What, EKaijuDevice Held, float X)
{
	const float Y = Ink.GetHigh() - 72.f;
	const float Words = X + Ink.ButtonWidth(Control, Held, 34.f) + 12.f;
	FInkText Style = Text(EInkFace::Regular, 20.f, Fog, EInkAlign::Left, 40);
	const float End = Words + Ink.Measure(What, Style);
	const FBox2f Area(FVector2f(X - 14.f, Y - 28.f), FVector2f(End + 14.f, Y + 28.f));
	if (Held == EKaijuDevice::Keyboard && Area.IsInside(Mouse / Scale))
	{
		Style.Color = Paper;
	}
	Ink.Button(Control, Held, X, Y, 34.f);
	Ink.Write(What, Words, Y + 7.f, Style);
	Prompts.Emplace(Control, Area);
	return End + 42.f;
}

void FKaijuMenu::DrawTitle(FKaijuInk& Ink)
{
	const float H = Ink.GetHigh();
	Shade(Ink, 1050.f, 0.84f);
	Ink.Fade(0, H - 260.f, Ink.GetWide(), 260.f, Fade(Night, 0.f), Fade(Night, 0.75f), true);
	const float In = FMath::Clamp(Time * 1.2f, 0.f, 1.f);
	Ink.Write(TEXT("KAIJU"), Margin - 8.f, 372.f, Text(EInkFace::Black, 176.f, Fade(Paper, In), EInkAlign::Left, 90));
	Ink.Box(Margin, 412.f, 470.f * FMath::InterpEaseOut(0.f, 1.f, In, 3.f), 3.f, Ember);
	Ink.Write(TEXT("Golem against Fenrir. The city stays broken."), Margin, 460.f, Text(EInkFace::Light, 27.f, Fade(Fog, In), EInkAlign::Left, 20));
	DrawItems(Ink, Margin, 600.f, 520.f, 64.f);
	DrawPrompts(Ink, Margin);
}

void FKaijuMenu::DrawChoose(FKaijuInk& Ink)
{
	const float H = Ink.GetHigh();
	Shade(Ink, 1150.f, 0.86f);
	Ink.Fade(0, H - 220.f, Ink.GetWide(), 220.f, Fade(Night, 0.f), Fade(Night, 0.7f), true);
	DrawHeading(Ink, TEXT("CHOOSE YOUR MONSTER"), Margin, 150.f);

	// The two names, far bigger than anything else.
	FItem& Names = Items[0];
	float X = Margin;
	for (int32 I = 0; I < 2; ++I)
	{
		const EMonsterKind Kind = (EMonsterKind)I;
		const bool bChosen = Names.Chosen == I;
		const float Wide = Ink.Write(NameOf(Kind), X - 4.f, 268.f, Text(bChosen ? EInkFace::Black : EInkFace::Light, 92.f, bChosen ? Paper : Fade(Steel, 0.75f), EInkAlign::Left, 40));
		if (bChosen)
		{
			Ink.Box(X, 292.f, Wide, 4.f, FMath::Lerp(Steel, ColorOf(Kind), FMath::Max(0.35f, Names.Lit)));
		}
		Names.OptionAreas[I] = FBox2f(FVector2f(X, 180.f), FVector2f(X + Wide, 300.f));
		X += Wide + 60.f;
	}
	Names.Area = FBox2f(FVector2f(Margin - 30.f, 175.f), FVector2f(X, 305.f));
	Ink.Box(Margin - 30.f, 190.f, 4.f, 106.f, Fade(Ember, Names.Lit));

	const EMonsterKind Kind = Session().GetChoice().Monster;
	const UKaijuMatchSubsystem* Now = Match();
	Ink.Write(KaijuControls::RoleOf(Kind), Margin, 350.f, Text(EInkFace::Light, 27.f, Fog));
	const AMonsterCharacter* Monster = Now ? Now->GetMonster(Kind) : nullptr;
	if (Monster && Monster->GetData())
	{
		const UMonsterData& Data = *Monster->GetData();
		double Fastest = 0.0;
		for (const float Speed : Data.Move.GearSpeeds)
		{
			Fastest = FMath::Max<double>(Fastest, Speed);
		}
		const TPair<const TCHAR*, float> Bars[] = { { TEXT("WEIGHT"), Data.Mass / 3.f }, { TEXT("SPEED"), (float)Fastest / 62.f }, { TEXT("HEALTH"), Data.Health / 4800.f } };
		float Y = 412.f;
		for (const TPair<const TCHAR*, float>& Bar : Bars)
		{
			Ink.Write(Bar.Key, Margin, Y, Text(EInkFace::Regular, 19.f, Steel, EInkAlign::Left, 140));
			Ink.Box(Margin + 150.f, Y - 9.f, 330.f, 4.f, Fade(Steel, 0.35f));
			Ink.Box(Margin + 150.f, Y - 9.f, 330.f * FMath::Clamp(Bar.Value, 0.05f, 1.f) * FMath::InterpEaseOut(0.f, 1.f, FMath::Clamp(Time * 2.f, 0.f, 1.f), 3.f), 4.f, ColorOf(Kind));
			Y += 38.f;
		}
	}

	// The rest of the list, below the monsters.
	FItem First = MoveTemp(Items[0]);
	Items.RemoveAt(0);
	const float Appeared = Time;
	Time = FMath::Max(Time, 1.f);
	DrawItems(Ink, Margin, 620.f, 640.f, 68.f);
	Time = Appeared;
	Items.Insert(MoveTemp(First), 0);
	DrawPrompts(Ink, Margin);
}

void FKaijuMenu::DrawJoin(FKaijuInk& Ink)
{
	const float W = Ink.GetWide(), H = Ink.GetHigh(), Middle = W * 0.5f;
	Ink.Box(0, 0, W, H, Fade(Night, 0.74f));
	const FKaijuPads& Pads = Owner.GetPads();
	const EMonsterKind Mine = Session().GetChoice().Monster;
	const bool bJoined = Pads.HasSecond();
	for (int32 I = 0; I < 2; ++I)
	{
		const EMonsterKind Kind = I == 0 ? Mine : OtherOf(Mine);
		const float X = Middle + (I == 0 ? -330.f : 330.f);
		const bool bReady = I == 0 || bJoined;
		Ink.Write(I == 0 ? TEXT("PLAYER ONE") : TEXT("PLAYER TWO"), X, H * 0.5f - 130.f, Text(EInkFace::Bold, 22.f, Fog, EInkAlign::Center, 260));
		Ink.Write(NameOf(Kind), X, H * 0.5f - 30.f, Text(EInkFace::Black, 84.f, bReady ? Paper : Fade(Steel, 0.6f), EInkAlign::Center, 40));
		Ink.Box(X - 120.f, H * 0.5f, 240.f, 3.f, bReady ? ColorOf(Kind) : Fade(Steel, 0.4f));
		const TCHAR* Holds = !bReady ? TEXT("Press any button on the second controller")
			: Pads.DeviceOf(I) == EKaijuDevice::Keyboard ? TEXT("Keyboard and mouse")
			: Pads.DeviceOf(I) == EKaijuDevice::PlayStation ? TEXT("PlayStation controller") : TEXT("Xbox controller");
		const float Pulse = bReady ? 1.f : 0.65f + 0.35f * FMath::Sin(Time * 4.f);
		Ink.Write(Holds, X, H * 0.5f + 50.f, Text(EInkFace::Regular, 25.f, Fade(bReady ? Fog : Flame, Pulse), EInkAlign::Center));
	}
	Ink.Box(Middle - 1.f, H * 0.5f - 150.f, 2.f, 220.f, Fade(Steel, 0.4f));
	const TCHAR* Note = bJoined ? TEXT("Ready.")
		: bWrongPad ? TEXT("That one is player one's. Press a button on the other controller.")
		: TEXT("With only one controller, player two takes it and player one plays with keyboard and mouse.");
	Ink.Write(Note, Middle, H * 0.5f + 190.f, Text(EInkFace::Regular, 24.f, bWrongPad ? Flame : Fog, EInkAlign::Center));
	DrawPrompt(Ink, EKaijuControl::Back, TEXT("Back"), Pads.DeviceOf(0), Middle - 45.f - Ink.ButtonWidth(EKaijuControl::Back, Pads.DeviceOf(0), 34.f) * 0.5f);
}

void FKaijuMenu::DrawControls(FKaijuInk& Ink)
{
	const float W = Ink.GetWide(), H = Ink.GetHigh();
	Ink.Box(0, 0, W, H, Fade(Night, IsOverFight() ? 0.55f : 0.86f));
	DrawHeading(Ink, TEXT("CONTROLS"), Margin, 118.f);
	FItem& Names = Items[0];
	float X = Margin;
	for (int32 I = 0; I < 2; ++I)
	{
		const EMonsterKind Kind = (EMonsterKind)I;
		const bool bShown = Kind == Shown;
		const float Wide = Ink.Write(NameOf(Kind), X, 200.f, Text(bShown ? EInkFace::Black : EInkFace::Light, 52.f, bShown ? Paper : Steel, EInkAlign::Left, 60));
		if (bShown)
		{
			Ink.Box(X, 216.f, Wide, 3.f, ColorOf(Kind));
		}
		Names.OptionAreas[I] = FBox2f(FVector2f(X - 25.f, 145.f), FVector2f(X + Wide + 25.f, 228.f));
		X += Wide + 50.f;
	}
	Names.Area = Names.OptionAreas[0] + Names.OptionAreas[1];
	Ink.Write(TEXT("Left and right: the other monster"), X + 10.f, 198.f, Text(EInkFace::Light, 21.f, Steel));

	const EKaijuDevice Held = Device();
	const float Room = 170.f;
	float Y = 296.f;
	for (int32 I = 0; I < 7; ++I, Y += 88.f)
	{
		const FKaijuMoveText& Move = KaijuControls::TextOf(Shown, (EMonsterMove)I);
		const float Wide = Ink.ButtonWidth((EKaijuControl)I, Held, 48.f);
		Ink.Button((EKaijuControl)I, Held, Margin + (110.f - Wide) * 0.5f, Y - 3.f, 48.f);
		Ink.Write(Move.Name, Margin + Room, Y - 6.f, Text(EInkFace::Bold, 27.f, I == 6 ? Flame : Paper));
		Ink.Write(Move.Line, Margin + Room, Y + 24.f, Text(EInkFace::Light, 22.f, Fog));
	}

	const float Right = FMath::Min(W - 560.f, 1240.f);
	Ink.Box(Right - 70.f, 262.f, 1.f, 590.f, Fade(Steel, 0.35f));
	const TPair<EKaijuControl, const TCHAR*> Rest[] = {
		{ EKaijuControl::Move, TEXT("Move") }, { EKaijuControl::Look, TEXT("Look around") }, { EKaijuControl::Sprint, TEXT("Run. Fenrir gains gears on straight runs.") },
		{ EKaijuControl::LockOn, TEXT("Keep the rival in view, on or off") }, { EKaijuControl::Pause, TEXT("Pause") } };
	Y = 290.f;
	for (const TPair<EKaijuControl, const TCHAR*>& One : Rest)
	{
		const float Wide = Ink.ButtonWidth(One.Key, Held, 44.f);
		Ink.Button(One.Key, Held, Right + (110.f - Wide) * 0.5f, Y - 8.f, 44.f);
		Ink.Write(One.Value, Right + 140.f, Y, Text(EInkFace::Regular, 23.f, Paper));
		Y += 66.f;
	}
	Y += 26.f;
	const TCHAR* Notes[] = {
		TEXT("A blow brings a damaged building down away from you."),
		TEXT("Until 3:33 whoever falls gets up again, angry."),
		TEXT("After 3:33 the next fall is the last.") };
	for (const TCHAR* Note : Notes)
	{
		Ink.Box(Right, Y - 9.f, 14.f, 2.f, Ember);
		Ink.Write(Note, Right + 34.f, Y, Text(EInkFace::Light, 22.f, Fog));
		Y += 42.f;
	}
	DrawPrompts(Ink, Margin);
}

void FKaijuMenu::DrawPanel(FKaijuInk& Ink, const TCHAR* Heading)
{
	const float H = Ink.GetHigh();
	Shade(Ink, Page == EMenuPage::Settings ? 1650.f : 1250.f, Page == EMenuPage::Settings ? 0.92f : 0.84f);
	const float Step = Page == EMenuPage::Settings ? 62.f : 66.f;
	const float Top = H * 0.5f - Step * Items.Num() * 0.5f;
	DrawHeading(Ink, Heading, Margin, Top - 40.f);
	DrawItems(Ink, Margin, Top + 40.f, Page == EMenuPage::Settings ? 760.f : 520.f, Step);
	DrawPrompts(Ink, Margin);
}

void FKaijuMenu::DrawPadLost(FKaijuInk& Ink)
{
	const float H = Ink.GetHigh();
	const int32 Who = Owner.GetPads().GetMissing();
	Shade(Ink, 1300.f, 0.85f);
	DrawHeading(Ink, TEXT("CONTROLLER LOST"), Margin, H * 0.5f - 190.f);
	Ink.Write(Who == 1 ? TEXT("Player two's controller is gone.") : Who == 0 ? TEXT("The controller is gone.") : TEXT("Ready again."), Margin, H * 0.5f - 120.f, Text(EInkFace::Bold, 44.f, Paper));
	Ink.Write(Who == 1 ? TEXT("Connect it again, or press a button on another one.") : Who == 0 ? TEXT("Connect it again, or go on with keyboard and mouse.") : TEXT("Go on when everyone is ready."), Margin, H * 0.5f - 70.f, Text(EInkFace::Light, 27.f, Fog));
	DrawItems(Ink, Margin, H * 0.5f + 40.f, 520.f, 66.f);
	DrawPrompts(Ink, Margin);
}

void FKaijuMenu::DrawResult(FKaijuInk& Ink)
{
	const UKaijuMatchSubsystem* Now = Match();
	if (!Now)
	{
		return;
	}
	const float H = Ink.GetHigh();
	Shade(Ink, 1450.f, 0.92f);
	const FMatch& Fight = Now->GetMatch();
	const bool bDraw = Fight.Winner == INDEX_NONE;
	const EMonsterKind Winner = (EMonsterKind)FMath::Max(0, Fight.Winner);
	DrawHeading(Ink, Fight.bDoubleKnockout ? TEXT("DOUBLE KNOCKOUT") : TEXT("THE LAST ONE STANDING"), Margin, 160.f);
	Ink.Write(bDraw ? TEXT("DRAW") : NameOf(Winner), Margin - 6.f, 290.f, Text(EInkFace::Black, 128.f, Paper, EInkAlign::Left, 50));
	Ink.Box(Margin, 318.f, 470.f, 3.f, bDraw ? Fog : ColorOf(Winner));
	Ink.Write(Clock(Fight.Clock) + (!bDraw && Fight.bDoubleKnockout ? TEXT(" of fight. The winner lost a smaller share of health.") : TEXT(" of fight")), Margin, 366.f, Text(EInkFace::Light, 27.f, Fog));

	const float Columns[2] = { Margin + 470.f, Margin + 650.f };
	float Y = 452.f;
	for (int32 I = 0; I < 2; ++I)
	{
		Ink.Write(NameOf((EMonsterKind)I), Columns[I], Y, Text(EInkFace::Bold, 21.f, ColorOf((EMonsterKind)I), EInkAlign::Right, 140));
	}
	const auto Row = [&](const TCHAR* What, const FString& Golem, const FString& Fenrir)
	{
		Y += 48.f;
		Ink.Write(What, Margin, Y, Text(EInkFace::Regular, 23.f, Fog));
		Ink.Write(Golem, Columns[0], Y, Text(EInkFace::Bold, 25.f, Paper, EInkAlign::Right));
		Ink.Write(Fenrir, Columns[1], Y, Text(EInkFace::Bold, 25.f, Paper, EInkAlign::Right));
		Ink.Box(Margin, Y + 14.f, Columns[1] - Margin, 1.f, Fade(Steel, 0.25f));
	};
	const FMatchTally& A = Now->GetTally(EMonsterKind::Golem);
	const FMatchTally& B = Now->GetTally(EMonsterKind::Fenrir);
	const auto Number = [](double Value) { return FString::Printf(TEXT("%.0f"), Value); };
	const auto Metres = [](double Value) { return FString::Printf(TEXT("%.0f m"), Value); };
	Row(TEXT("Damage dealt"), Number(A.DamageDealt), Number(B.DamageDealt));
	Row(TEXT("Buildings brought down"), Number(A.Buildings), Number(B.Buildings));
	Row(TEXT("Longest throw"), Metres(A.LongestThrow), Metres(B.LongestThrow));
	Row(TEXT("Falls before 3:33"), Number(Fight.Fighters[0].Falls.Num()), Number(Fight.Fighters[1].Falls.Num()));
	DrawItems(Ink, Margin, Y + 110.f, 520.f, 62.f);
	DrawPrompts(Ink, Margin);
}
