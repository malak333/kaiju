#include "Player/KaijuPlayerController.h"
#include "AudioMixerBlueprintLibrary.h"
#include "Bot/KaijuBotController.h"
#include "Camera/CameraRules.h"
#include "Camera/KaijuCameraManager.h"
#include "City/BuildingData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Effects/KaijuEffects.h"
#include "EngineUtils.h"
#if GAME_INPUT_SUPPORT
#include "GameInputBaseIncludes.h"
#include "GameInputBaseModule.h"
#endif
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Engine/LocalPlayer.h"
#include "EnhancedInputComponent.h"
#include "EnhancedInputSubsystems.h"
#include "Framework/Application/SlateApplication.h"
#include "InputAction.h"
#include "InputMappingContext.h"
#include "InputModifiers.h"
#include "Kaiju.h"
#include "KaijuUnits.h"
#include "Match/KaijuMatchSubsystem.h"
#include "Match/KaijuSession.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Sky/KaijuSky.h"
#include "Misc/Paths.h"
#include "Player/KaijuControls.h"
#include "Player/KaijuHUD.h"
#include "Player/KaijuInk.h"
#include "Player/KaijuViewport.h"
#include "UnrealClient.h"

namespace
{
	/** Degrees the view starts turned past the rival when nothing keeps it in view */
	constexpr double SlightlyPast = 5.0;
	/** Degrees per second at full stick */
	constexpr float StickYaw = 140.f;
	constexpr float StickPitch = 80.f;
	/** Degrees for what the engine makes of one count of the mouse, and that is 0.07 already (AxisConfig in its BaseInput.ini). */
	constexpr float MouseTurn = 1.f;
	/** Seconds. A mouse is at rest while its player still looks where it pointed the view, so the lock-on waits longer for it. */
	constexpr double MouseStays = 1.5;
	/** Degrees. A hand that clicks moves the mouse a little, too. Only more than this is meant, and forgotten at so many a second. */
	constexpr double MouseMeans = 3.0;
	constexpr double MouseForgets = 8.0;
}

AKaijuPlayerController::AKaijuPlayerController()
{
	PlayerCameraManagerClass = AKaijuCameraManager::StaticClass();
}

void AKaijuPlayerController::BuildInput()
{
	const auto Make = [this](const TCHAR* Name, EInputActionValueType Type)
	{
		UInputAction* Action = NewObject<UInputAction>(this, Name);
		Action->ValueType = Type;
		return Action;
	};
	Move = Make(TEXT("Move"), EInputActionValueType::Axis2D);
	Move->AccumulationBehavior = EInputActionAccumulationBehavior::Cumulative;
	LookStick = Make(TEXT("LookStick"), EInputActionValueType::Axis2D);
	LookMouse = Make(TEXT("LookMouse"), EInputActionValueType::Axis2D);
	Sprint = Make(TEXT("Sprint"), EInputActionValueType::Boolean);
	LockOn = Make(TEXT("LockOn"), EInputActionValueType::Boolean);
	Pausing = Make(TEXT("Pause"), EInputActionValueType::Boolean);
	Reset = Make(TEXT("Reset"), EInputActionValueType::Boolean);
	Swap = Make(TEXT("Swap"), EInputActionValueType::Boolean);

	Mapping = NewObject<UInputMappingContext>(this, TEXT("MonsterControls"));
	const auto Upward = [this] { return NewObject<UInputModifierSwizzleAxis>(this); };
	const auto Reverse = [this] { return NewObject<UInputModifierNegate>(this); };
	const auto DeadZone = [this] { return NewObject<UInputModifierDeadZone>(this); };

	// MapKey returns a reference that the next MapKey can move, so each key is finished in one statement.
	Mapping->MapKey(Move, EKeys::W).Modifiers = { Upward() };
	Mapping->MapKey(Move, EKeys::S).Modifiers = { Upward(), Reverse() };
	Mapping->MapKey(Move, EKeys::A).Modifiers = { Reverse() };
	Mapping->MapKey(Move, EKeys::D);
	Mapping->MapKey(Move, EKeys::Gamepad_Left2D).Modifiers = { DeadZone() };
	Mapping->MapKey(LookStick, EKeys::Gamepad_Right2D).Modifiers = { DeadZone() };
	Mapping->MapKey(LookMouse, EKeys::Mouse2D);
	const auto Bind = [this](UInputAction* Action, EKaijuControl Control)
	{
		const FKaijuKeys& Keys = KaijuControls::KeysOf(Control);
		for (const FKey& Key : { Keys.Keyboard, Keys.Keyboard2, Keys.Pad })
		{
			if (Key.IsValid())
			{
				Mapping->MapKey(Action, Key);
			}
		}
	};
	Bind(Sprint, EKaijuControl::Sprint);
	Bind(LockOn, EKaijuControl::LockOn);
	Bind(Pausing, EKaijuControl::Pause);
	for (int32 I = 0; I < 7; ++I)
	{
		Moves.Add(Make(*StaticEnum<EMonsterMove>()->GetNameStringByValue(I), EInputActionValueType::Boolean));
		Bind(Moves[I], (EKaijuControl)I);
	}
	Mapping->MapKey(Reset, EKeys::R);
	Mapping->MapKey(Swap, EKeys::Tab);
	Mapping->MapKey(Swap, EKeys::Gamepad_Special_Left);
}

void AKaijuPlayerController::SetupInputComponent()
{
	Super::SetupInputComponent();
	BuildInput();

	UEnhancedInputComponent* Input = CastChecked<UEnhancedInputComponent>(InputComponent);
	Input->BindAction(Move, ETriggerEvent::Triggered, this, &ThisClass::OnMove);
	Input->BindAction(LookStick, ETriggerEvent::Triggered, this, &ThisClass::OnLookStick);
	Input->BindAction(LookMouse, ETriggerEvent::Triggered, this, &ThisClass::OnLookMouse);
	// Every frame while held, so a monster taken over mid-sprint sprints too.
	Input->BindAction(Sprint, ETriggerEvent::Triggered, this, &ThisClass::OnSprint);
	Input->BindAction(Sprint, ETriggerEvent::Completed, this, &ThisClass::OnSprint);
	for (int32 I = 0; I < Moves.Num(); ++I)
	{
		Input->BindAction(Moves[I], ETriggerEvent::Started, this, &ThisClass::OnPress, (EMonsterMove)I);
		Input->BindAction(Moves[I], ETriggerEvent::Completed, this, &ThisClass::OnRelease, (EMonsterMove)I);
		Input->BindAction(Moves[I], ETriggerEvent::Canceled, this, &ThisClass::OnRelease, (EMonsterMove)I);
	}
	Input->BindAction(LockOn, ETriggerEvent::Started, this, &ThisClass::OnLockOn);
	Input->BindAction(Pausing, ETriggerEvent::Started, this, &ThisClass::OnPause);
	Input->BindAction(Reset, ETriggerEvent::Started, this, &ThisClass::OnReset);
	Input->BindAction(Swap, ETriggerEvent::Started, this, &ThisClass::OnSwap);

	if (UEnhancedInputLocalPlayerSubsystem* Subsystem = ULocalPlayer::GetSubsystem<UEnhancedInputLocalPlayerSubsystem>(GetLocalPlayer()))
	{
		Subsystem->AddMappingContext(Mapping, 0);
	}
	if (UKaijuEffects* Effects = GetWorld()->GetSubsystem<UKaijuEffects>())
	{
		Effects->OnShake.AddUObject(this, &ThisClass::OnShake);
	}
}

void AKaijuPlayerController::OnPossess(APawn* InPawn)
{
	Super::OnPossess(InPawn);
	LookAhead();
}

AMonsterCharacter* AKaijuPlayerController::GetWatched() const
{
	AMonsterCharacter* Mine = Cast<AMonsterCharacter>(GetPawn());
	return Mine ? Mine : Cast<AMonsterCharacter>(GetViewTarget());
}

void AKaijuPlayerController::LookAhead()
{
	const AMonsterCharacter* Monster = GetWatched();
	if (Monster && Monster->GetData())
	{
		SetControlRotation(FRotator(Monster->GetData()->Camera.RestPitch, Monster->GetActorRotation().Yaw, 0.0));
	}
}

void AKaijuPlayerController::LookAt(const AMonsterCharacter& Rival)
{
	const AMonsterCharacter* Mine = GetWatched();
	if (Mine && Mine->GetData())
	{
		const FMonsterCameraStats Camera = Framing(*Mine);
		const FVector To = Rival.GetActorLocation() - Mine->GetActorLocation();
		// Without the lock-on, ahead is where the view looks, and that shouldn't be the next house.
		const double Past = IsLockedOn() ? KaijuCamera::PastRival(Camera.LockOn, To.Size2D() / Kaiju::Metre, Camera.Distance) : SlightlyPast;
		SetControlRotation(FRotator(Camera.RestPitch, To.Rotation().Yaw - Past, 0.0));
	}
}

FMonsterCameraStats AKaijuPlayerController::Framing(const AMonsterCharacter& Monster) const
{
	const AKaijuCameraManager* Camera = Cast<AKaijuCameraManager>(PlayerCameraManager);
	return Camera ? Camera->Framing(Monster) : Monster.GetData()->Camera;
}

int32 AKaijuPlayerController::GetIndex() const
{
	const UGameInstance* Game = GetLocalPlayer() ? GetLocalPlayer()->GetGameInstance() : nullptr;
	return Game && Game->GetFirstGamePlayer() != GetLocalPlayer() ? 1 : 0;
}

bool AKaijuPlayerController::IsInMatch() const
{
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	return Match && Match->GetMatch().Phase != EMatchPhase::Waiting;
}

bool AKaijuPlayerController::HasView() const
{
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	return !Match || Match->IsOwnView();
}

bool AKaijuPlayerController::IsLockedOn() const
{
	if (bWantsLock)
	{
		return *bWantsLock;
	}
	// Nobody steers the view of a player who only watches.
	const UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	return !GetPawn() || (IsInMatch() && Session && Session->bLockOn[GetIndex()]);
}

void AKaijuPlayerController::PlayerTick(float DeltaTime)
{
	Super::PlayerTick(DeltaTime);
	Untouched += DeltaTime;
	Pushed = FMath::Max(0.0, Pushed - MouseForgets * DeltaTime);
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	const AMonsterCharacter* Mine = GetWatched();
	const AMonsterCharacter* Rival = Match && Mine ? Match->RivalOf(Mine) : nullptr;
	if (!Rival || Rival == Mine || !IsLockedOn())
	{
		return;
	}
	const auto Flies = [](const AMonsterCharacter* One) { return One->GetMonsterMovement()->GetFight().State == EMonsterState::Launched; };
	const FMonsterCameraStats Camera = Framing(*Mine);
	FRotator View = GetControlRotation();
	View.Yaw = KaijuCamera::LockOn(Camera.LockOn, View.Yaw, FVector2D(Rival->GetActorLocation() - Mine->GetActorLocation()) / Kaiju::Metre, Camera.Distance, Untouched,
		Flies(Mine) || Flies(Rival), DeltaTime);
	View.Pitch = KaijuCamera::Level(Camera, FRotator::NormalizeAxis(View.Pitch), Untouched, DeltaTime);
	SetControlRotation(View);
}

void AKaijuPlayerController::LetGo()
{
	FlushPressedKeys();
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->SetSprint(false);
	}
	for (int32 I = 0; I < 7; ++I)
	{
		if (Held & (1 << I))
		{
			OnRelease((EMonsterMove)I);
		}
	}
}

void AKaijuPlayerController::OnShake(const FVector& Origin, double Strength, double Reach)
{
	const UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	UKaijuViewport* Screen = UKaijuViewport::Of(this);
	const AMonsterCharacter* Mine = Cast<AMonsterCharacter>(GetPawn());
	if (!Mine || !Session || !Session->GetSave().bVibration || !Screen || Screen->GetPads().DeviceOf(GetIndex()) == EKaijuDevice::Keyboard)
	{
		return;
	}
	// Felt where the monster stands. Steps are a faint tick, blows and falling buildings a push.
	const double Near = FMath::Clamp(1.4 - FVector::Dist(Origin, Mine->GetActorLocation()) / (Reach * Kaiju::Metre), 0.0, 1.0);
	const double Felt = FMath::Square(FMath::Clamp(Strength, 0.0, 1.0) * Near);
	if (Felt > 0.03)
	{
		PlayDynamicForceFeedback(Felt, 0.08 + Felt * 0.32, Felt > 0.2, true, Felt > 0.2, true);
	}
}

void AKaijuPlayerController::UpdateForceFeedback(IInputInterface* Interface, const int32 ControllerId)
{
	// The engine writes to every controller in every frame, even a zero, and even to one that nobody holds.
	const FForceFeedbackValues Now = bForceFeedbackEnabled ? ForceFeedbackValues : FForceFeedbackValues();
	const auto Same = [](float A, float B) { return A == B || (A > 0.f && B > 0.f && FMath::Abs(A - B) < 0.04f); };
	if (!Same(Now.LeftLarge, Told.LeftLarge) || !Same(Now.LeftSmall, Told.LeftSmall) || !Same(Now.RightLarge, Told.RightLarge) || !Same(Now.RightSmall, Told.RightSmall))
	{
		Told = Now;
		Super::UpdateForceFeedback(Interface, ControllerId);
	}
}

void AKaijuPlayerController::OnMove(const FInputActionValue& Value)
{
	if (APawn* Monster = GetPawn())
	{
		const FVector2D Stick = Value.Get<FVector2D>();
		double Yaw = GetControlRotation().Yaw;
		const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
		const AMonsterCharacter* Mine = GetWatched();
		const AMonsterCharacter* Rival = Match && Mine ? Match->RivalOf(Mine) : nullptr;
		if (Rival && Rival != Mine && IsLockedOn())
		{
			Yaw = KaijuCamera::Ahead(Mine->GetData()->Camera.LockOn, Yaw, FVector2D(Rival->GetActorLocation() - Mine->GetActorLocation()) / Kaiju::Metre, Untouched);
		}
		const FRotationMatrix View(FRotator(0.0, Yaw, 0.0));
		Monster->AddMovementInput(View.GetUnitAxis(EAxis::X) * Stick.Y + View.GetUnitAxis(EAxis::Y) * Stick.X);
	}
}

double AKaijuPlayerController::Turn(double Yaw, double Pitch)
{
	const UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	const double Speed = Session ? Session->GetSave().LookSpeed : 1.0;
	AddYawInput(Yaw * Speed);
	// In one long frame a mouse can come further than half a turn, and that would count as the other way.
	AddPitchInput(FMath::Clamp(Pitch * Speed, -90.0, 90.0) * (Session && Session->GetSave().bInvertLook ? -1.0 : 1.0));
	return FVector2D(Yaw, Pitch).Size() * Speed;
}

void AKaijuPlayerController::OnLookStick(const FInputActionValue& Value)
{
	const FVector2D Stick = Value.Get<FVector2D>();
	if (!Stick.IsNearlyZero() && HasView())
	{
		const float Dt = GetWorld()->GetDeltaSeconds();
		Turn(Stick.X * StickYaw * Dt, Stick.Y * StickPitch * Dt);
		Untouched = 0.0;
	}
}

void AKaijuPlayerController::OnLookMouse(const FInputActionValue& Value)
{
	const FVector2D Mouse = Value.Get<FVector2D>();
	if (!Mouse.IsNearlyZero() && HasView())
	{
		Pushed = FMath::Min(Pushed + Turn(Mouse.X * MouseTurn, Mouse.Y * MouseTurn), MouseMeans * 2.0);
		Untouched = Pushed > MouseMeans ? -MouseStays : Untouched;
	}
}

void AKaijuPlayerController::OnSprint(const FInputActionValue& Value)
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->SetSprint(Value.Get<bool>());
	}
}

void AKaijuPlayerController::OnPress(EMonsterMove Which)
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Held |= 1 << (int32)Which;
		Monster->GetMonsterMovement()->PressMove(Which);
		const FMonsterFight& Fight = Monster->GetMonsterMovement()->GetFight();
		UE_LOG(LogKaiju, Verbose, TEXT("Player %d presses move %d with %s: state %d, busy with %d, ultimate %.2f"), GetIndex(), (int32)Which, *Monster->GetName(), (int32)Fight.State,
			Fight.IsBusy() ? (int32)Fight.Move : -1, Monster->GetUltimate());
	}
}

void AKaijuPlayerController::OnRelease(EMonsterMove Which)
{
	Held &= ~(1 << (int32)Which);
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->ReleaseMove(Which);
	}
}

void AKaijuPlayerController::OnLockOn()
{
	bWantsLock = !IsLockedOn();
	Untouched = 100.0;
	UKaijuSession* Session = GetGameInstance() ? GetGameInstance()->GetSubsystem<UKaijuSession>() : nullptr;
	if (Session && IsInMatch())
	{
		Session->bLockOn[GetIndex()] = *bWantsLock;
	}
	if (AKaijuHUD* Mine = Cast<AKaijuHUD>(MyHUD))
	{
		// A thumb presses the stick by accident sooner or later, and should learn what changed.
		Mine->Note(EKaijuControl::LockOn, *bWantsLock ? TEXT("Keeps the rival in view") : TEXT("Free view"), KaijuPaint::Paper);
	}
}

void AKaijuPlayerController::OnPause()
{
	const UKaijuMatchSubsystem* Match = GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
	UKaijuViewport* Screen = UKaijuViewport::Of(this);
	const bool bOver = Match && Match->GetMatch().Phase >= EMatchPhase::Over;
	if (Screen && !bOver)
	{
		Screen->GetMenu().Open(EMenuPage::Pause, GetIndex());
	}
}

void AKaijuPlayerController::KaijuDebug()
{
	if (AKaijuHUD* Mine = Cast<AKaijuHUD>(MyHUD))
	{
		GAreScreenMessagesEnabled = Mine->bShowNumbers = !Mine->bShowNumbers;
	}
}

namespace
{
	AMonsterCharacter* Named(const UObject* Context, const FString& Kind)
	{
		const UKaijuMatchSubsystem* Match = Context->GetWorld()->GetSubsystem<UKaijuMatchSubsystem>();
		return Match->GetMonster(Kind.StartsWith(TEXT("F")) ? EMonsterKind::Fenrir : EMonsterKind::Golem);
	}
}

void AKaijuPlayerController::KaijuClock(float Seconds)
{
	GetWorld()->GetSubsystem<UKaijuMatchSubsystem>()->SetClock(Seconds);
}

void AKaijuPlayerController::KaijuWound(const FString& Kind, float Damage)
{
	if (AMonsterCharacter* Monster = Named(this, Kind))
	{
		Monster->Hurt(Damage);
	}
}

void AKaijuPlayerController::KaijuUltimate(const FString& Kind, float Share)
{
	if (AMonsterCharacter* Monster = Named(this, Kind))
	{
		Monster->SetUltimate(Share);
	}
}

void AKaijuPlayerController::KaijuBot(const FString& Level)
{
	const int64 Value = StaticEnum<EBotLevel>()->GetValueByNameString(Level);
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (!It->GetController())
		{
			AKaijuBotController::Take(**It, Value == INDEX_NONE ? EBotLevel::Normal : (EBotLevel)Value, 1);
		}
	}
}

void AKaijuPlayerController::KaijuPlace(float X, float Y, float Yaw)
{
	if (AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->SetActorLocation(FVector(X * Kaiju::Metre, Y * Kaiju::Metre, Monster->GetActorLocation().Z), false, nullptr, ETeleportType::TeleportPhysics);
		Monster->GetMonsterMovement()->SetHeading(Yaw);
		LookAhead();
	}
}

AMonsterCharacter* AKaijuPlayerController::FindRival() const
{
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (*It != GetPawn())
		{
			return *It;
		}
	}
	return nullptr;
}

void AKaijuPlayerController::KaijuPress(EMonsterMove Button)
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->PressMove(Button);
	}
}

void AKaijuPlayerController::KaijuRelease(EMonsterMove Button)
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->ReleaseMove(Button);
	}
}

void AKaijuPlayerController::KaijuRivalPress(EMonsterMove Button)
{
	if (const AMonsterCharacter* Rival = FindRival())
	{
		Rival->GetMonsterMovement()->PressMove(Button);
	}
}

void AKaijuPlayerController::KaijuRivalRelease(EMonsterMove Button)
{
	if (const AMonsterCharacter* Rival = FindRival())
	{
		Rival->GetMonsterMovement()->ReleaseMove(Button);
	}
}

void AKaijuPlayerController::KaijuRivalPlace(float X, float Y, float Yaw)
{
	if (AMonsterCharacter* Rival = FindRival())
	{
		Rival->SetActorLocation(FVector(X * Kaiju::Metre, Y * Kaiju::Metre, Rival->GetActorLocation().Z), false, nullptr, ETeleportType::TeleportPhysics);
		Rival->GetMonsterMovement()->SetHeading(Yaw);
	}
}

void AKaijuPlayerController::KaijuMeter(float Share)
{
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		It->SetUltimate(Share);
	}
}

void AKaijuPlayerController::KaijuHurt(float Damage)
{
	if (AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->Hurt(Damage);
	}
}

void AKaijuPlayerController::KaijuEnrage()
{
	if (AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->Fall();
		Monster->Rise(1.0);
	}
}

void AKaijuPlayerController::KaijuHouse(float X, float Y, int32 Class, bool bDown)
{
	const EBuildingClass Type = (EBuildingClass)FMath::Clamp(Class, 0, 2);
	const double Tall = Type == EBuildingClass::Weak ? 30.0 : Type == EBuildingClass::Medium ? 90.0 : 200.0;
	ADestructibleBuilding* House = ADestructibleBuilding::Spawn(*GetWorld(), *UBuildingData::MakeBlock(Type, FVector2D(34.0, 44.0), Tall, Tall * 0.15), FVector(X, Y, 0.0) * Kaiju::Metre);
	if (UKaijuCitySubsystem* City = bDown ? GetWorld()->GetSubsystem<UKaijuCitySubsystem>() : nullptr)
	{
		City->Hit(*House, FBuildingHit(), true);
	}
}

void AKaijuPlayerController::KaijuHold(FName Key)
{
	KaijuPadHold(0, Key);
}

void AKaijuPlayerController::KaijuLetGo(FName Key)
{
	KaijuPadLetGo(0, Key);
}

void AKaijuPlayerController::KaijuMouse(float X, float Y)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->SimulateMouse(FVector2D(X, Y));
	}
}

void AKaijuPlayerController::KaijuClick(float X, float Y)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		FVector2D Size;
		Screen->GetViewportSize(Size);
		Screen->GetMenu().MouseTo(FVector2f(X * Size.X, Y * Size.Y), true);
		KaijuTap(EKeys::LeftMouseButton.GetFName());
	}
}

void AKaijuPlayerController::KaijuDrag(float X, float Y, float ToX, float ToY)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		FVector2D Size;
		Screen->GetViewportSize(Size);
		Screen->GetMenu().MouseTo(FVector2f(X * Size.X, Y * Size.Y), true);
		KaijuHold(EKeys::LeftMouseButton.GetFName());
		Screen->GetMenu().MouseTo(FVector2f(ToX * Size.X, ToY * Size.Y), true);
		KaijuLetGo(EKeys::LeftMouseButton.GetFName());
	}
}

void AKaijuPlayerController::KaijuTap(FName Key)
{
	KaijuPadTap(0, Key);
}

void AKaijuPlayerController::KaijuPadHold(int32 Pad, FName Key)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->Simulate(FKey(Key), IE_Pressed, Pad);
	}
}

void AKaijuPlayerController::KaijuPadTap(int32 Pad, FName Key)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->Simulate(FKey(Key), IE_Pressed, Pad);
		Screen->After(0.1f, [Screen = TWeakObjectPtr<UKaijuViewport>(Screen), Key, Pad]
		{
			if (Screen.IsValid())
			{
				Screen->Simulate(FKey(Key), IE_Released, Pad);
			}
		});
	}
}

void AKaijuPlayerController::KaijuPadLetGo(int32 Pad, FName Key)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->Simulate(FKey(Key), IE_Released, Pad);
	}
}

void AKaijuPlayerController::KaijuPadCable(int32 Pad, int32 In)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->SimulateCable(In != 0, Pad);
	}
}

void AKaijuPlayerController::KaijuAway(int32 Away)
{
	FSlateApplication::Get().OnApplicationActivationChanged(Away == 0);
}

void AKaijuPlayerController::KaijuPadStick(int32 Pad, FName Key, float Value)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->SimulateAxis(FKey(Key), Value, Pad);
	}
}

void AKaijuPlayerController::KaijuPadInBackground()
{
#if GAME_INPUT_SUPPORT
	if (IGameInput* GameInput = FGameInputBaseModule::GetGameInput())
	{
		GameInput->SetFocusPolicy(GameInputEnableBackgroundInput);
	}
#endif
}

void AKaijuPlayerController::KaijuShot(float After, const FString& Name)
{
	KaijuSeries(After, 1.f, 1, Name);
}

void AKaijuPlayerController::Later(float Seconds, TUniqueFunction<void()> What)
{
	if (UKaijuViewport* Screen = UKaijuViewport::Of(this))
	{
		Screen->After(Seconds, MoveTemp(What));
	}
}

void AKaijuPlayerController::KaijuSeries(float After, float Every, int32 Count, const FString& Name)
{
	for (int32 I = 0; I < Count; ++I)
	{
		const FString File = FPaths::ProjectSavedDir() / TEXT("Pictures") / Name + (Count > 1 ? FString::Printf(TEXT("_%02d.png"), I) : TEXT(".png"));
		Later(After + I * Every, [File] { FScreenshotRequest::RequestScreenshot(File, true, false); });
	}
	Later(After + (Count - 1) * Every + 0.5f, [] { FPlatformMisc::RequestExit(false); });
}

void AKaijuPlayerController::KaijuRecord(float Seconds, const FString& Name)
{
	UAudioMixerBlueprintLibrary::StartRecordingOutput(this, Seconds);
	Later(Seconds, [Screen = TWeakObjectPtr<UKaijuViewport>(UKaijuViewport::Of(this)), Name]
	{
		if (Screen.IsValid())
		{
			UAudioMixerBlueprintLibrary::StopRecordingOutput(Screen->GetWorld(), EAudioRecordingExportType::WavFile, Name, FString());
		}
	});
	Later(Seconds + 2.f, [] { FPlatformMisc::RequestExit(false); });
}

void AKaijuPlayerController::KaijuAfter(float Seconds, const FString& Command)
{
	Later(Seconds, [Screen = TWeakObjectPtr<UKaijuViewport>(UKaijuViewport::Of(this)), Command]
	{
		// To whoever is the first player by then, because the level may be another one.
		if (AKaijuPlayerController* Player = Screen.IsValid() ? Screen->GetPlayer(0) : nullptr)
		{
			Player->ConsoleCommand(Command);
		}
	});
}

void AKaijuPlayerController::KaijuView(float Yaw, float Distance)
{
	if (AKaijuCameraManager* Camera = Cast<AKaijuCameraManager>(PlayerCameraManager))
	{
		Camera->TestYaw = Yaw;
		Camera->TestDistance = Distance;
	}
}

void AKaijuPlayerController::OnReset()
{
	if (!IsInMatch())
	{
		RestartLevel();
	}
}

void AKaijuPlayerController::OnSwap()
{
	if (IsInMatch())
	{
		return;
	}
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (!It->GetController())
		{
			Possess(*It);
			return;
		}
	}
}

void AKaijuPlayerController::KaijuEye(float X, float Y, float Z, float Pitch, float Yaw, float FieldOfView)
{
	ACameraActor* Eye = GetWorld()->SpawnActor<ACameraActor>(FVector(X, Y, Z) * Kaiju::Metre, FRotator(Pitch, Yaw, 0.0));
	Eye->GetCameraComponent()->SetFieldOfView(FieldOfView);
	Eye->GetCameraComponent()->SetConstraintAspectRatio(false);
	SetViewTarget(Eye);
}

void AKaijuPlayerController::KaijuStorm(float Share)
{
	if (UKaijuSky* Sky = GetWorld()->GetSubsystem<UKaijuSky>())
	{
		Sky->SetStorm(Share);
	}
}

void AKaijuPlayerController::KaijuWreck(float Damage, float Push)
{
	UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (!City || !GetPawn())
	{
		return;
	}
	const FVector2D From = FVector2D(GetPawn()->GetActorLocation()) / Kaiju::Metre;
	ADestructibleBuilding* Nearest = nullptr;
	for (ADestructibleBuilding* Building : City->GetBuildings())
	{
		if (Building && Building->IsStanding() && (!Nearest || Building->GetFootprint().Distance(From) < Nearest->GetFootprint().Distance(From)))
		{
			Nearest = Building;
		}
	}
	if (Nearest)
	{
		FBuildingHit Blow;
		Blow.Direction = FVector2D(GetPawn()->GetActorForwardVector());
		Blow.Damage = Damage;
		Blow.Push = Push;
		Blow.Height = 25.0;
		City->Hit(*Nearest, Blow);
	}
}
