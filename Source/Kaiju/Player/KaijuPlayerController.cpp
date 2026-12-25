#include "Player/KaijuPlayerController.h"
#include "AudioMixerBlueprintLibrary.h"
#include "Camera/KaijuCameraManager.h"
#include "City/BuildingData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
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
#include "InputAction.h"
#include "InputMappingContext.h"
#include "InputModifiers.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Sky/KaijuSky.h"
#include "Misc/Paths.h"
#include "TimerManager.h"
#include "UnrealClient.h"

namespace
{
	/** Degrees per second at full stick, and degrees per mouse count. */
	constexpr float StickYaw = 140.f;
	constexpr float StickPitch = 80.f;
	constexpr float MouseTurn = 0.07f;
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
	Light = Make(TEXT("Light"), EInputActionValueType::Boolean);
	Heavy = Make(TEXT("Heavy"), EInputActionValueType::Boolean);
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
	Mapping->MapKey(Sprint, EKeys::LeftShift);
	Mapping->MapKey(Sprint, EKeys::Gamepad_RightTrigger);
	Mapping->MapKey(Light, EKeys::LeftMouseButton);
	Mapping->MapKey(Light, EKeys::Gamepad_FaceButton_Left);
	Mapping->MapKey(Heavy, EKeys::RightMouseButton);
	Mapping->MapKey(Heavy, EKeys::Gamepad_FaceButton_Top);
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
	Input->BindAction(Light, ETriggerEvent::Started, this, &ThisClass::OnLight);
	Input->BindAction(Heavy, ETriggerEvent::Started, this, &ThisClass::OnHeavy);
	Input->BindAction(Reset, ETriggerEvent::Started, this, &ThisClass::OnReset);
	Input->BindAction(Swap, ETriggerEvent::Started, this, &ThisClass::OnSwap);

	if (UEnhancedInputLocalPlayerSubsystem* Subsystem = ULocalPlayer::GetSubsystem<UEnhancedInputLocalPlayerSubsystem>(GetLocalPlayer()))
	{
		Subsystem->AddMappingContext(Mapping, 0);
	}
}

void AKaijuPlayerController::OnPossess(APawn* InPawn)
{
	Super::OnPossess(InPawn);
	LookAhead();
}

void AKaijuPlayerController::LookAhead()
{
	const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn());
	if (Monster && Monster->GetData())
	{
		SetControlRotation(FRotator(Monster->GetData()->Camera.RestPitch, Monster->GetActorRotation().Yaw, 0.0));
	}
}

void AKaijuPlayerController::OnMove(const FInputActionValue& Value)
{
	if (APawn* Monster = GetPawn())
	{
		const FVector2D Stick = Value.Get<FVector2D>();
		const FRotationMatrix View(FRotator(0.0, GetControlRotation().Yaw, 0.0));
		Monster->AddMovementInput(View.GetUnitAxis(EAxis::X) * Stick.Y + View.GetUnitAxis(EAxis::Y) * Stick.X);
	}
}

void AKaijuPlayerController::OnLookStick(const FInputActionValue& Value)
{
	const FVector2D Stick = Value.Get<FVector2D>();
	const float Dt = GetWorld()->GetDeltaSeconds();
	AddYawInput(Stick.X * StickYaw * Dt);
	AddPitchInput(Stick.Y * StickPitch * Dt);
}

void AKaijuPlayerController::OnLookMouse(const FInputActionValue& Value)
{
	const FVector2D Mouse = Value.Get<FVector2D>();
	AddYawInput(Mouse.X * MouseTurn);
	AddPitchInput(Mouse.Y * MouseTurn);
}

void AKaijuPlayerController::OnSprint(const FInputActionValue& Value)
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->SetSprint(Value.Get<bool>());
	}
}

void AKaijuPlayerController::OnLight()
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->Press(EStrikeClass::Light);
	}
}

void AKaijuPlayerController::OnHeavy()
{
	if (const AMonsterCharacter* Monster = Cast<AMonsterCharacter>(GetPawn()))
	{
		Monster->GetMonsterMovement()->Press(EStrikeClass::Heavy);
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
	InputKey(FInputKeyEventArgs::CreateSimulated(FKey(Key), IE_Pressed, 1));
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

void AKaijuPlayerController::KaijuSeries(float After, float Every, int32 Count, const FString& Name)
{
	for (int32 I = 0; I < Count; ++I)
	{
		const FString File = FPaths::ProjectSavedDir() / TEXT("Pictures") / Name + (Count > 1 ? FString::Printf(TEXT("_%02d.png"), I) : TEXT(".png"));
		FTimerHandle Take;
		GetWorldTimerManager().SetTimer(Take, [File] { FScreenshotRequest::RequestScreenshot(File, true, false); }, After + I * Every, false);
	}
	FTimerHandle Leave;
	GetWorldTimerManager().SetTimer(Leave, FTimerDelegate::CreateWeakLambda(this, [this] { ConsoleCommand(TEXT("quit")); }), After + (Count - 1) * Every + 0.5f, false);
}

void AKaijuPlayerController::KaijuRecord(float Seconds, const FString& Name)
{
	UAudioMixerBlueprintLibrary::StartRecordingOutput(this, Seconds);
	FTimerHandle Stop, Leave;
	GetWorldTimerManager().SetTimer(Stop, FTimerDelegate::CreateWeakLambda(this, [this, Name]
	{
		UAudioMixerBlueprintLibrary::StopRecordingOutput(this, EAudioRecordingExportType::WavFile, Name, FString());
	}), Seconds, false);
	GetWorldTimerManager().SetTimer(Leave, FTimerDelegate::CreateWeakLambda(this, [this] { ConsoleCommand(TEXT("quit")); }), Seconds + 2.f, false);
}

void AKaijuPlayerController::KaijuAfter(float Seconds, const FString& Command)
{
	FTimerHandle Later;
	GetWorldTimerManager().SetTimer(Later, FTimerDelegate::CreateWeakLambda(this, [this, Command] { ConsoleCommand(Command); }), Seconds, false);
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
	RestartLevel();
}

void AKaijuPlayerController::OnSwap()
{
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
