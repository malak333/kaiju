#include "Player/KaijuHUD.h"
#include "Camera/KaijuCameraManager.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Combat/KaijuCombatSubsystem.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Font.h"
#include "Engine/GameInstance.h"
#include "EngineUtils.h"
#include "KaijuUnits.h"
#include "Match/FallDanger.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/KaijuSession.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Player/KaijuInk.h"
#include "Player/KaijuPlayerController.h"
#include "Player/KaijuViewport.h"

using namespace KaijuPaint;

namespace
{
	/** The part that was just lost waits this long, and then runs out. */
	constexpr float RecentWaits = 0.55f;
	constexpr float RecentRuns = 0.45f;
	constexpr float LowHealth = 0.25f;
	constexpr float NoteStays = 1.3f;
	constexpr float RebuildToldFor = 5.f;
	constexpr float ReminderFor = 20.f;
	constexpr int32 ReminderFights = 3;
	/** The reminder's lines, and how far its first one is above the bottom of the screen */
	constexpr float ReminderStep = 46.f;
	constexpr float ReminderTop = 78.f + ReminderStep * 7.f;
	constexpr float Edge = 64.f;
	/** With so much of its body in the picture a rival is found without help. It takes less to lose it again, or the arrow would flicker. */
	constexpr float EnoughToFind = 0.3f;
	constexpr float TooLittle = 0.15f;

	FInkText Text(EInkFace Face, float Size, const FLinearColor& Color, EInkAlign Align = EInkAlign::Left, int32 Spacing = 0)
	{
		FInkText Style;
		Style.Face = Face;
		Style.Size = Size;
		Style.Color = Color;
		Style.Align = Align;
		Style.Spacing = Spacing;
		Style.Shadow = 0.85f;
		return Style;
	}

	bool IsGolem(const AMonsterCharacter& Monster) { return Monster.GetMonsterMovement()->GetMoveStats().TopGear() == 0; }
	const TCHAR* NameOf(const AMonsterCharacter& Monster) { return IsGolem(Monster) ? TEXT("GOLEM") : TEXT("FENRIR"); }
}

void AKaijuHUD::BeginPlay()
{
	Super::BeginPlay();
	if (UKaijuCombatSubsystem* Combat = GetWorld()->GetSubsystem<UKaijuCombatSubsystem>())
	{
		Combat->OnMove.AddWeakLambda(this, [this](const AMonsterCharacter& Who, EMonsterMove Button, EMoveNews What)
		{
			if (&Who == GetOwningPawn())
			{
				Explain(Button, What);
			}
		});
		Combat->OnHit.AddWeakLambda(this, [this](const FKaijuHitEvent& Event)
		{
			const AMonsterCharacter* Victim = Event.Victim.Get();
			if (!Victim || !bShowNumbers)
			{
				return;
			}
			const TCHAR* What = Event.bCrash ? TEXT("crashes")
				: Event.Outcome.Reaction == EHitReaction::Launch ? TEXT("is launched")
				: Event.Outcome.Reaction == EHitReaction::Shove ? TEXT("is shoved")
				: Event.Outcome.Reaction == EHitReaction::Flinch ? TEXT("flinches") : TEXT("holds");
			LastHit = FString::Printf(TEXT("%s %s: %.0f damage"), *Victim->GetData()->DisplayName.ToString(), What, Event.Outcome.Damage);
			const double Speed = Event.Outcome.Velocity.Size();
			if (Speed > 0.0)
			{
				LastHit += FString::Printf(TEXT(", %.0f m/s"), Speed);
			}
		});
	}
}

void AKaijuHUD::Explain(EMonsterMove Button, EMoveNews What)
{
	const TCHAR* Why = What == EMoveNews::NeedsRubble ? TEXT("No rubble close enough")
		: What == EMoveNews::NeedsWounds ? TEXT("Nothing to heal")
		: What == EMoveNews::NeedsMeter ? TEXT("Not charged yet")
		: What == EMoveNews::TooSoon ? TEXT("Not again yet") : nullptr;
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	if (Why && Match && Match->IsFighting())
	{
		Note((EKaijuControl)Button, Why, Flame);
		Match->Play(Match->GetData().MenuBack, 0.6f);
	}
}

void AKaijuHUD::Note(EKaijuControl Button, const TCHAR* Words, const FLinearColor& Color)
{
	NoteButton = Button;
	NoteWords = Words;
	NoteColor = Color;
	NoteAge = 0.f;
}

EKaijuDevice AKaijuHUD::GetDevice() const
{
	UKaijuViewport* Screen = UKaijuViewport::Of(this);
	const AKaijuPlayerController* Player = Cast<AKaijuPlayerController>(PlayerOwner);
	return Screen && Player ? Screen->GetPads().DeviceOf(Player->GetIndex()) : EKaijuDevice::Keyboard;
}

bool AKaijuHUD::ToScreen(const FKaijuInk& Ink, const FVector& Place, FVector2f& Out) const
{
	const FVector At = Canvas->Project(Place, false);
	Out = FVector2f(At.X, At.Y) / Ink.GetScale();
	return At.Z > 0.0;
}

void AKaijuHUD::DrawHUD()
{
	Super::DrawHUD();
	const AMonsterCharacter* Mine = Cast<AMonsterCharacter>(GetOwningPawn());
	if (!Mine)
	{
		Mine = PlayerOwner ? Cast<AMonsterCharacter>(PlayerOwner->GetViewTarget()) : nullptr;
	}
	if (!Mine || !Mine->GetData() || !Canvas || !Canvas->Canvas)
	{
		return;
	}
	if (bShowNumbers)
	{
		DrawNumbers(*Mine);
	}
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	UKaijuViewport* Screen = UKaijuViewport::Of(this);
	if (!Match || !Match->IsFighting() || !Match->IsOwnView() || (Screen && Screen->GetMenu().IsOpen()))
	{
		return;
	}
	const AMonsterCharacter* Rival = Match->RivalOf(Mine);
	if (!Rival || !Rival->GetData())
	{
		return;
	}
	FKaijuInk Ink(*Canvas->Canvas, Canvas->SizeX, Canvas->SizeY);
	const float Dt = GetWorld()->GetDeltaSeconds();
	DrawDanger(Ink, *Mine);
	DrawWhereRival(Ink, *Mine, *Rival, *Match, Dt);
	DrawMine(Ink, *Mine, Dt);
	DrawRival(Ink, *Rival, Dt);
	DrawHint(Ink, *Mine, Dt);
	DrawReminder(Ink, *Mine, *Match);
}

void AKaijuHUD::Follow(FHealth& Health, float Share, float Dt) const
{
	if (Share < Health.Shown - 0.0005f)
	{
		Health.SinceHit = 0.f;
		Health.Flash = 1.f;
	}
	Health.SinceHit += Dt;
	Health.Flash = FMath::Max(0.f, Health.Flash - Dt * 4.f);
	// Losing is at once. Healing fills up visibly.
	Health.Shown = Share < Health.Shown ? Share : FMath::FInterpTo(Health.Shown, Share, Dt, 5.f);
	if (Health.SinceHit > RecentWaits)
	{
		Health.Recent = FMath::Max(Health.Shown, Health.Recent - RecentRuns * Dt);
	}
	Health.Recent = FMath::Max(Health.Recent, Health.Shown);
}

void AKaijuHUD::DrawHealth(FKaijuInk& Ink, const FHealth& Health, float X, float Y, float Wide, float Tall) const
{
	const float Pulse = Health.Shown < LowHealth ? 0.5f + 0.5f * FMath::Sin(GetWorld()->GetTimeSeconds() * 5.f) : 0.f;
	Ink.Box(X - 3.f, Y - 3.f, Wide + 6.f, Tall + 6.f, Fade(Night, 0.72f));
	Ink.Box(X, Y, Wide, Tall, Fade(Slate, 0.85f));
	Ink.Box(X, Y, Wide * Health.Recent, Tall, FMath::Lerp(Ember, Paper, Health.Flash));
	const FLinearColor Full = FMath::Lerp(Fog, Paper, 0.6f);
	const FLinearColor Color = Health.Shown < LowHealth ? FMath::Lerp(Ember, Flame, Pulse) : Full;
	Ink.Fade(X, Y, Wide * Health.Shown, Tall, Color, Color * FLinearColor(0.72f, 0.74f, 0.77f, 1.f), true);
	for (int32 I = 1; I < 4; ++I)
	{
		Ink.Box(X + Wide * I * 0.25f - 1.f, Y, 2.f, Tall, Fade(Night, 0.55f));
	}
	Ink.Frame(X - 4.f, Y - 4.f, Wide + 8.f, Tall + 8.f, 1.f, Fade(Fog, 0.35f + 0.5f * Health.Flash));
}

void AKaijuHUD::DrawMine(FKaijuInk& Ink, const AMonsterCharacter& Mine, float Dt)
{
	const float Wide = 470.f;
	const float X = Edge, Y = Ink.GetHigh() - 118.f;
	Follow(MyHealth, Mine.GetHealthShare(), Dt);
	Ink.Fade(0.f, Y - 130.f, Ink.GetWide(), Ink.GetHigh() - Y + 130.f, Fade(Night, 0.f), Fade(Night, 0.5f), true);
	const float Name = Ink.Write(NameOf(Mine), X - 2.f, Y - 20.f, Text(EInkFace::Bold, 30.f, Paper, EInkAlign::Left, 110));
	if (Mine.IsEnraged())
	{
		Ink.Write(TEXT("ENRAGED"), X + Name + 22.f, Y - 21.f, Text(EInkFace::Bold, 19.f, Ember, EInkAlign::Left, 160));
	}
	DrawHealth(Ink, MyHealth, X, Y, Wide, 16.f);
	DrawUltimate(Ink, Mine, X, Y + 38.f, Wide, Dt);
	if (IsGolem(Mine))
	{
		DrawRebuild(Ink, Mine, X + Wide + 26.f, Y - 14.f, Dt);
	}
	else
	{
		DrawGears(Ink, Mine, X + Wide, Y - 34.f);
	}
}

void AKaijuHUD::DrawRebuild(FKaijuInk& Ink, const AMonsterCharacter& Mine, float X, float Y, float Dt)
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	const UMonsterMovementComponent& Movement = *Mine.GetMonsterMovement();
	const EMonsterState State = Movement.GetFight().State;
	bCanRebuild = Mine.GetHealthShare() < 0.85 && State != EMonsterState::Fallen && State != EMonsterState::Pinned && State != EMonsterState::Held && City
		&& City->NearestPile(FVector2D(Mine.GetActorLocation()) / Kaiju::Metre, Movement.GetFightStats().Signature.Within);
	RebuildSeen = FMath::FInterpConstantTo(RebuildSeen, bCanRebuild ? 1.f : 0.f, Dt, 5.f);
	if (RebuildSeen > 0.f)
	{
		const float Button = Ink.Button(EKaijuControl::Signature, GetDevice(), X, Y, 42.f, RebuildSeen);
		Ink.Write(TEXT("REBUILD"), X + Button + 14.f, Y + 9.f, Text(EInkFace::Bold, 25.f, Fade(Paper, RebuildSeen), EInkAlign::Left, 110));
	}
}

void AKaijuHUD::DrawUltimate(FKaijuInk& Ink, const AMonsterCharacter& Mine, float X, float Y, float Wide, float Dt)
{
	const float Share = Mine.GetUltimate();
	UltimateShown = FMath::FInterpTo(UltimateShown, Share, Dt, 8.f);
	const bool bReady = Share >= 1.f;
	ReadyFor = bReady ? ReadyFor + Dt : 0.f;
	if (bReady && !bReadyTold)
	{
		const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
		Match->Play(Match->GetData().UltimateReady);
	}
	bReadyTold = bReady;

	Ink.Box(X - 3.f, Y - 3.f, Wide + 6.f, 13.f, Fade(Night, 0.72f));
	if (!bReady)
	{
		if (NoteButton == EKaijuControl::Ultimate && NoteAge < 0.5f)
		{
			// This is the bar that has to be full.
			Ink.Frame(X - 5.f, Y - 5.f, Wide + 10.f, 17.f, 2.f, Fade(Flame, 1.f - NoteAge * 2.f));
		}
		Ink.Box(X, Y, Wide, 7.f, Fade(Slate, 0.85f));
		Ink.Fade(X, Y, Wide * UltimateShown, 7.f, Fade(Ember, 0.55f), Ember);
		return;
	}
	const float Beat = 0.5f + 0.5f * FMath::Sin(ReadyFor * 5.f);
	const float Burst = FMath::Max(0.f, 1.f - ReadyFor * 1.6f);
	// Light runs out from it once, and it keeps glowing.
	Ink.Fade(X, Y - 16.f, Wide, 16.f, Fade(Ember, 0.f), Fade(Ember, 0.25f + 0.2f * Beat + 0.5f * Burst), true);
	Ink.Fade(X, Y + 7.f, Wide, 18.f, Fade(Ember, 0.25f + 0.2f * Beat + 0.5f * Burst), Fade(Ember, 0.f), true);
	Ink.Box(X, Y, Wide, 7.f, FMath::Lerp(FMath::Lerp(Ember, Flame, 0.35f + 0.65f * Beat), Paper, Burst));
	const float Size = 42.f;
	const float At = X + Wide + 26.f;
	const float Button = Ink.Button(EKaijuControl::Ultimate, GetDevice(), At, Y + 2.f, Size);
	Ink.Write(IsGolem(Mine) ? TEXT("LANDSLIDE") : TEXT("UNCHAINED"), At + Button + 14.f, Y + 11.f, Text(EInkFace::Bold, 25.f, FMath::Lerp(Flame, Paper, Beat * 0.6f), EInkAlign::Left, 110));
}

void AKaijuHUD::DrawGears(FKaijuInk& Ink, const AMonsterCharacter& Mine, float X, float Y) const
{
	const UMonsterMovementComponent& Movement = *Mine.GetMonsterMovement();
	const FMonsterMoveState& State = Movement.GetMoveState();
	const int32 Top = Movement.GetMoveStats().TopGear();
	const float Wide = 40.f, Tall = 16.f, Lean = 9.f;
	X -= Top * (Wide + 7.f) - 7.f + Lean;
	for (int32 I = 0; I < Top; ++I, X += Wide + 7.f)
	{
		const auto Slanted = [&](float From, float To, const FLinearColor& Color)
		{
			const FVector2f Corners[] = { { X + From + Lean, Y }, { X + To + Lean, Y }, { X + To, Y + Tall }, { X + From, Y + Tall } };
			Ink.Shape(Corners, Color);
		};
		Slanted(-2.f, Wide + 2.f, Fade(Night, 0.7f));
		if (I < State.Gear)
		{
			Slanted(0.f, Wide, State.Gear == Top ? Flame : Ice);
		}
		else if (I == State.Gear && State.GearFill > 0.02)
		{
			Slanted(0.f, Wide * State.GearFill, Fade(Ice, 0.5f));
		}
	}
}

void AKaijuHUD::DrawRival(FKaijuInk& Ink, const AMonsterCharacter& Rival, float Dt)
{
	const float Wide = FMath::Min(620.f, Ink.GetWide() - 2.f * Edge - 260.f);
	const float X = (Ink.GetWide() - Wide) * 0.5f, Y = 128.f;
	Follow(RivalHealth, Rival.GetHealthShare(), Dt);
	// Behind the clock and the bars it is always a little dark, whatever the sky does.
	Ink.Fade(0.f, 0.f, Ink.GetWide(), 200.f, Fade(Night, 0.45f), Fade(Night, 0.f), true);
	Ink.Write(NameOf(Rival), X - 1.f, Y - 14.f, Text(EInkFace::Bold, 23.f, Paper, EInkAlign::Left, 130));
	if (Rival.IsEnraged())
	{
		Ink.Write(TEXT("ENRAGED"), X + Wide, Y - 14.f, Text(EInkFace::Bold, 17.f, Ember, EInkAlign::Right, 160));
	}
	DrawHealth(Ink, RivalHealth, X, Y, Wide, 10.f);
	const float Ultimate = Rival.GetUltimate();
	// Only when it matters: a full one is a reason to be careful.
	if (Ultimate >= 1.f)
	{
		const float Beat = 0.6f + 0.4f * FMath::Sin(GetWorld()->GetTimeSeconds() * 5.f);
		Ink.Box(X, Y + 18.f, Wide, 3.f, Fade(Ember, Beat));
	}
}

bool AKaijuHUD::IsCovered(const AMonsterCharacter& Mine, const AMonsterCharacter& Rival) const
{
	// Walls between the camera and the own monster are cut away, so only what stands beyond it counts, and is still there to be seen.
	const AKaijuCameraManager* Eyes = Cast<AKaijuCameraManager>(PlayerOwner->PlayerCameraManager);
	const FVector Camera = PlayerOwner->PlayerCameraManager->GetCameraLocation();
	const double Skips = FVector::Dist(Camera, Mine.GetActorLocation());
	for (const double High : { 0.5, 0.95 })
	{
		const FVector To = Rival.GetFeet() + FVector(0.0, 0.0, Rival.GetData()->Height * High * Kaiju::Metre);
		const FVector Way = To - Camera;
		TArray<FHitResult> Walls;
		GetWorld()->LineTraceMultiByObjectType(Walls, Camera + Way.GetSafeNormal() * Skips, To, FCollisionObjectQueryParams(ECC_Building));
		if (Way.Size() < Skips || !Walls.ContainsByPredicate([Eyes](const FHitResult& Wall) { return !Eyes || !Eyes->SeesThrough(Wall.GetActor()); }))
		{
			return false;
		}
	}
	return true;
}

bool AKaijuHUD::IsInPicture(const FKaijuInk& Ink, const AMonsterCharacter& Rival, float Share) const
{
	const TArray<FVector> Joints = Rival.GetJoints();
	int32 Seen = 0;
	for (const FVector& Joint : Joints)
	{
		FVector2f At;
		Seen += ToScreen(Ink, Joint, At) && At.X > 0.f && At.X < Ink.GetWide() && At.Y > 0.f && At.Y < Ink.GetHigh() ? 1 : 0;
	}
	return Seen >= Joints.Num() * Share;
}

void AKaijuHUD::DrawWhereRival(FKaijuInk& Ink, const AMonsterCharacter& Mine, const AMonsterCharacter& Rival, const UKaijuMatchSubsystem& Match, float Dt)
{
	const float W = Ink.GetWide(), H = Ink.GetHigh();
	const int32 Far = FMath::RoundToInt(FVector::Dist2D(Mine.GetActorLocation(), Rival.GetActorLocation()) / Kaiju::Metre / 5.0) * 5;
	TCHAR Number[16];
	FCString::Snprintf(Number, UE_ARRAY_COUNT(Number), TEXT("%d m"), Far);

	bRivalInPicture = IsInPicture(Ink, Rival, bRivalInPicture ? TooLittle : EnoughToFind);
	Outside = bRivalInPicture ? 0.f : FMath::FInterpConstantTo(Outside, 1.f, Dt, 5.f);
	if (bRivalInPicture)
	{
		FVector2f At;
		Covered = FMath::FInterpConstantTo(Covered, IsCovered(Mine, Rival) ? 1.f : 0.f, Dt, 4.f);
		if (Covered > 0.f && ToScreen(Ink, Rival.GetFeet() + FVector(0.0, 0.0, Rival.GetData()->Height * 1.15 * Kaiju::Metre), At))
		{
			// Behind houses: a mark over its head, below what is written at the top.
			At.X = FMath::Clamp(At.X, 60.f, W - 60.f);
			At.Y = FMath::Clamp(At.Y, 240.f, H - 200.f);
			const FVector2f Shade[] = { At + FVector2f(0.f, 7.f), At + FVector2f(-25.f, -24.f), At + FVector2f(25.f, -24.f) };
			Ink.Shape(Shade, Fade(Night, 0.6f * Covered));
			const FVector2f Mark[] = { At, At + FVector2f(-17.f, -20.f), At + FVector2f(17.f, -20.f) };
			Ink.Shape(Mark, Fade(Ember, Covered));
			Ink.Write(Number, At.X, At.Y - 32.f, Text(EInkFace::Bold, 25.f, Fade(Paper, Covered), EInkAlign::Center));
		}
		return;
	}
	Covered = 0.f;
	// Beside or behind: an arrow on the edge of the screen, at the height that says how far round it is.
	const FRotator View = PlayerOwner->PlayerCameraManager->GetCameraRotation();
	const FVector To = Rival.GetActorLocation() - PlayerOwner->PlayerCameraManager->GetCameraLocation();
	const double Turn = FMath::FindDeltaAngleDegrees(View.Yaw, To.Rotation().Yaw);
	const float Side = Turn >= 0.0 ? 1.f : -1.f;
	const float Round = FMath::Clamp((float)(FMath::Abs(Turn) - 35.0) / 145.f, 0.f, 1.f);
	// Above the list of buttons, while there is one.
	const float Lowest = Side > 0.f && ShowsReminder(Match) ? H - ReminderTop - 62.f : H;
	const FVector2f Tip(Side > 0.f ? W - 44.f : 44.f, FMath::Min(H * FMath::Lerp(0.44f, 0.68f, Round), Lowest));
	const FVector2f Back(-Side * 26.f, 0.f), Up(0.f, 20.f);
	const FVector2f Shade[] = { Tip + FVector2f(Side * 7.f, 0.f), Tip + Back * 1.25f - Up * 1.4f, Tip + Back * 1.25f + Up * 1.4f };
	Ink.Shape(Shade, Fade(Night, 0.6f * Outside));
	const FVector2f Arrow[] = { Tip, Tip + Back - Up, Tip + Back + Up };
	Ink.Shape(Arrow, Fade(Ember, Outside));
	Ink.Write(Number, Tip.X - Side * 40.f, Tip.Y + 9.f, Text(EInkFace::Bold, 25.f, Fade(Paper, Outside), Side > 0.f ? EInkAlign::Right : EInkAlign::Left));
}

void AKaijuHUD::DrawDanger(FKaijuInk& Ink, const AMonsterCharacter& Mine)
{
	const FFallDanger Danger = KaijuFalls::DangerAt(*GetWorld(), FVector2D(Mine.GetActorLocation()) / Kaiju::Metre, Mine.GetData()->Radius, Mine.GetData()->Height, &Mine);
	if (!Danger)
	{
		return;
	}
	const float W = Ink.GetWide(), H = Ink.GetHigh();
	const float Urgent = FMath::Clamp(1.f - (float)Danger.TimeLeft / 3.5f, 0.2f, 1.f);
	const float Beat = 0.5f + 0.5f * FMath::Sin(GetWorld()->GetTimeSeconds() * FMath::Lerp(8.f, 20.f, Urgent));

	// The edge of the screen it comes from glows.
	const FVector2D From = -Danger.Building->GetPiece().Direction;
	const FVector Camera = PlayerOwner->PlayerCameraManager->GetCameraRotation().Vector();
	const double Turn = FMath::FindDeltaAngleDegrees(FMath::RadiansToDegrees(FMath::Atan2(Camera.Y, Camera.X)), FMath::RadiansToDegrees(FMath::Atan2(From.Y, From.X)));
	const FLinearColor Glow = Fade(Ember, (0.35f + 0.35f * Beat) * Urgent), None = Fade(Ember, 0.f);
	if (FMath::Abs(Turn) < 45.0)
	{
		Ink.Fade(0, 0, W, 190.f, Glow, None, true);
	}
	else if (FMath::Abs(Turn) > 135.0)
	{
		Ink.Fade(0, H - 190.f, W, 190.f, None, Glow, true);
	}
	else if (Turn > 0.0)
	{
		Ink.Fade(W - 210.f, 0, 210.f, H, None, Glow);
	}
	else
	{
		Ink.Fade(0, 0, 210.f, H, Glow, None);
	}

	// On the street, the shortest way out.
	const FVector Feet = Mine.GetFeet();
	const FVector Out(Danger.WayOut, 0.0), Aside(-Danger.WayOut.Y, Danger.WayOut.X, 0.0);
	const double First = Mine.GetData()->Radius + 6.0;
	for (int32 I = 0; I < 3; ++I)
	{
		const double Far = First + I * 9.0;
		const auto Spot = [&](double Along, double Side) { return Feet + (Out * Along + Aside * Side + FVector(0, 0, 0.5)) * Kaiju::Metre; };
		const FVector Points[] = { Spot(Far + 6.0, 0.0), Spot(Far + 2.0, 0.0), Spot(Far - 2.5, 8.0), Spot(Far + 1.5, 8.0), Spot(Far - 2.5, -8.0), Spot(Far + 1.5, -8.0) };
		FVector2f Seen[6];
		bool bAll = true;
		for (int32 P = 0; P < 6; ++P)
		{
			bAll &= ToScreen(Ink, Points[P], Seen[P]);
		}
		if (bAll)
		{
			const float Runs = FMath::Frac(GetWorld()->GetTimeSeconds() * 2.f - I * 0.28f);
			const FLinearColor Color = Fade(Flame, 0.45f + 0.55f * (1.f - Runs));
			const FVector2f Left[] = { Seen[0], Seen[3], Seen[2], Seen[1] };
			const FVector2f Right[] = { Seen[0], Seen[1], Seen[4], Seen[5] };
			Ink.Shape(Left, Color);
			Ink.Shape(Right, Color);
		}
	}

	const float X = W * 0.5f, Y = H * 0.27f;
	FInkText Words = Text(EInkFace::Black, 44.f, FMath::Lerp(Ember, Flame, Beat), EInkAlign::Center, 90);
	Ink.Write(TEXT("GET CLEAR"), X, Y, Words);
	const float Left = FMath::Clamp((float)Danger.TimeLeft / 4.f, 0.f, 1.f);
	Ink.Box(X - 130.f * Left, Y + 16.f, 260.f * Left, 4.f, Flame);
}

void AKaijuHUD::DrawHint(FKaijuInk& Ink, const AMonsterCharacter& Mine, float Dt)
{
	const EMonsterState State = Mine.GetMonsterMovement()->GetFight().State;
	const bool bPinned = State == EMonsterState::Pinned || State == EMonsterState::Held;
	// The middle belongs to the fight, so this is explained there only until it is known.
	const bool bRubble = !bPinned && bCanRebuild && RebuildTold < RebuildToldFor && IsNew();
	const bool bShow = bPinned || bRubble;
	HintSeen = FMath::FInterpConstantTo(HintSeen, bShow ? 1.f : 0.f, Dt, 5.f);
	RebuildTold += bRubble ? Dt : 0.f;
	NoteAge += Dt;
	if (bPinned)
	{
		DrawWords(Ink, EKaijuControl::Light, TEXT("Press again and again to break free"), Paper, HintSeen, 1.f + 0.12f * FMath::Sin(GetWorld()->GetTimeSeconds() * 22.f));
	}
	else if (NoteAge < NoteStays)
	{
		DrawWords(Ink, NoteButton, NoteWords, NoteColor, FMath::Clamp((NoteStays - NoteAge) * 4.f, 0.f, 1.f), 1.f);
	}
	else if (bShow)
	{
		DrawWords(Ink, EKaijuControl::Signature, TEXT("Rebuild from this rubble"), Paper, HintSeen, 1.f);
	}
}

void AKaijuHUD::DrawWords(FKaijuInk& Ink, EKaijuControl Control, const TCHAR* Words, const FLinearColor& Color, float Seen, float Grown) const
{
	constexpr float Size = 46.f;
	const FInkText Style = Text(EInkFace::Regular, 27.f, Fade(Color, Seen));
	const float Button = Ink.ButtonWidth(Control, GetDevice(), Size);
	const float Wide = Button + 16.f + Ink.Measure(Words, Style);
	const float X = (Ink.GetWide() - Wide) * 0.5f, Y = Ink.GetHigh() * 0.79f;
	Ink.Cloud(X - 160.f, Y - 75.f, Wide + 320.f, 150.f, Fade(Night, 0.65f * Seen));
	Ink.Button(Control, GetDevice(), X + Size * (1.f - Grown) * 0.5f, Y, Size * Grown, Seen);
	Ink.Write(Words, X + Button + 16.f, Y + 10.f, Style);
}

bool AKaijuHUD::IsNew() const
{
	const UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	return Session && !Session->AreBots() && Session->GetSave().Fights < ReminderFights;
}

bool AKaijuHUD::ShowsReminder(const UKaijuMatchSubsystem& Match) const
{
	return IsNew() && Match.GetClock() <= ReminderFor;
}

void AKaijuHUD::DrawReminder(FKaijuInk& Ink, const AMonsterCharacter& Mine, const UKaijuMatchSubsystem& Match) const
{
	if (!ShowsReminder(Match))
	{
		return;
	}
	const float Time = Match.GetClock();
	const float Seen = FMath::Min(FMath::Clamp(Time * 2.f, 0.f, 1.f), FMath::Clamp((ReminderFor - Time) * 1.5f, 0.f, 1.f));
	const float Right = Ink.GetWide() - Edge;
	float Y = Ink.GetHigh() - ReminderTop;
	Ink.Cloud(Right - 420.f, Y - 130.f, 420.f + Edge * 5.f, ReminderStep * 8.f + 260.f, Fade(Night, 0.6f * Seen));
	const EMonsterKind Kind = IsGolem(Mine) ? EMonsterKind::Golem : EMonsterKind::Fenrir;
	for (int32 I = 0; I < 8; ++I, Y += ReminderStep)
	{
		// The seven moves, and running, which matters as much.
		const EKaijuControl Control = I == 0 ? EKaijuControl::Sprint : (EKaijuControl)(I - 1);
		const TCHAR* Name = I == 0 ? TEXT("Run") : KaijuControls::TextOf(Kind, (EMonsterMove)(I - 1)).Name;
		const float Wide = Ink.ButtonWidth(Control, GetDevice(), 36.f);
		Ink.Button(Control, GetDevice(), Right - 36.f - (Wide - 36.f) * 0.5f, Y, 36.f, Seen);
		Ink.Write(Name, Right - 72.f, Y + 7.f, Text(EInkFace::Regular, 22.f, Fade(I == 7 ? Flame : Paper, Seen), EInkAlign::Right));
	}
}

void AKaijuHUD::Write(const FString& Words, float X, float Y)
{
	const float Scale = Canvas->ClipY / 1080.f;
	const float Size = 1.6f * Scale;
	DrawText(Words, FLinearColor::Black, (X + 2.f) * Scale, (Y + 2.f) * Scale, GEngine->GetMediumFont(), Size);
	DrawText(Words, FLinearColor::White, X * Scale, Y * Scale, GEngine->GetMediumFont(), Size);
}

void AKaijuHUD::DrawNumbers(const AMonsterCharacter& Mine)
{
	const UMonsterMovementComponent& Movement = *Mine.GetMonsterMovement();
	const FMonsterMoveState& State = Movement.GetMoveState();
	const FMonsterMoveStats& Stats = Movement.GetMoveStats();
	FString Numbers = FString::Printf(TEXT("%s   mass %.0f   %s\n%.0f m/s"), *Mine.GetData()->DisplayName.ToString(), Mine.GetData()->Mass,
		*StaticEnum<EMonsterState>()->GetDisplayNameTextByValue((int64)Movement.GetFight().State).ToString(), Mine.GetVelocity().Size2D() / Kaiju::Metre);
	if (Stats.TopGear() > 0)
	{
		Numbers += FString::Printf(TEXT("   gear %d of %d   next %.0f%%"), State.Gear, Stats.TopGear(), State.GearFill * 100.0);
	}
	if (Movement.IsOnRubble())
	{
		Numbers += TEXT("   rubble");
	}
	Write(Numbers, 40.f, 200.f);

	float Y = 290.f;
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (It->GetData())
		{
			Write(FString::Printf(TEXT("%s   %.0f of %.0f"), *It->GetData()->DisplayName.ToString(), It->GetHealth(), It->GetData()->Health), 40.f, Y);
			Y += 34.f;
		}
	}
	Write(LastHit, 40.f, Y + 10.f);
}
