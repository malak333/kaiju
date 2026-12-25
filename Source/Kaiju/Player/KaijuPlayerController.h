#pragma once

#include "Camera/CameraRules.h"
#include "GameFramework/PlayerController.h"
#include "GenericPlatform/IInputInterface.h"
#include "Rules/FightRules.h"
#include "KaijuPlayerController.generated.h"

class AMonsterCharacter;
class UInputAction;
class UInputMappingContext;
struct FInputActionValue;

/** Turns a keyboard, mouse or controller into what the monster should do. */
UCLASS()
class KAIJU_API AKaijuPlayerController : public APlayerController
{
	GENERATED_BODY()

public:
	AKaijuPlayerController();

	/** Looks the way the monster faces, up from knee height. */
	void LookAhead();
	/** Looks past its own monster at another one, a little to the side of the line between them. */
	void LookAt(const AMonsterCharacter& Rival);

	/** Lets go of every button, for when a menu takes over. */
	void LetGo();

	bool IsLockedOn() const;
	/** 0 for the first player, 1 for the second */
	int32 GetIndex() const;

	virtual void PlayerTick(float DeltaTime) override;

	/** For the console and for taking pictures: metres and degrees. */
	UFUNCTION(Exec)
	void KaijuPlace(float X, float Y, float Yaw);
	UFUNCTION(Exec)
	void KaijuLight() { OnPress(EMonsterMove::Light); }
	UFUNCTION(Exec)
	void KaijuHeavy() { OnPress(EMonsterMove::Heavy); }
	UFUNCTION(Exec)
	void KaijuSwap() { OnSwap(); }
	/** Speed, state, gears and the last blow in plain text. */
	UFUNCTION(Exec)
	void KaijuDebug();
	/** Jumps to a time on the match clock, in seconds. */
	UFUNCTION(Exec)
	void KaijuClock(float Seconds);
	/** Takes health from Golem or Fenrir, and fills an ultimate. */
	UFUNCTION(Exec)
	void KaijuWound(const FString& Kind, float Damage);
	UFUNCTION(Exec)
	void KaijuUltimate(const FString& Kind, float Share);
	/** The computer takes over the monster nobody plays: Easy, Normal or Hard. */
	UFUNCTION(Exec)
	void KaijuBot(const FString& Level);
	/** Moves the mouse to a place in the menu, in shares of the screen, and clicks there. */
	UFUNCTION(Exec)
	void KaijuClick(float X, float Y);
	/** Moves the mouse by so many counts in the fight, to the right and up. */
	UFUNCTION(Exec)
	void KaijuMouse(float X, float Y);
	/** Presses a key and lets it go again. */
	UFUNCTION(Exec)
	void KaijuTap(FName Key);
	UFUNCTION(Exec)
	void KaijuLetGo(FName Key);
	/** The same for controllers that don't exist, numbered from 0. A stick is held until it gets a 0. */
	UFUNCTION(Exec)
	void KaijuPadTap(int32 Pad, FName Key);
	UFUNCTION(Exec)
	void KaijuPadHold(int32 Pad, FName Key);
	UFUNCTION(Exec)
	void KaijuPadLetGo(int32 Pad, FName Key);
	UFUNCTION(Exec)
	void KaijuPadStick(int32 Pad, FName Key, float Value);
	/** Presses the left mouse button at one place, moves to another and lets go there. Shares of the screen. */
	UFUNCTION(Exec)
	void KaijuDrag(float X, float Y, float ToX, float ToY);
	/** 0 pulls its cable out, 1 plugs it in again. */
	UFUNCTION(Exec)
	void KaijuPadCable(int32 Pad, int32 In);
	/** 1 puts another program in front of the game, as Alt+Tab does, and 0 brings the game back. */
	UFUNCTION(Exec)
	void KaijuAway(int32 Away);
	/** The button of any move goes down, and comes up again: Light, Heavy, Guard, Grab, Travel, Signature, Ultimate. */
	UFUNCTION(Exec)
	void KaijuPress(EMonsterMove Button);
	UFUNCTION(Exec)
	void KaijuRelease(EMonsterMove Button);
	/** The same for the monster nobody plays, which can also be put somewhere and told to walk that way. */
	UFUNCTION(Exec)
	void KaijuRivalPress(EMonsterMove Button);
	UFUNCTION(Exec)
	void KaijuRivalRelease(EMonsterMove Button);
	UFUNCTION(Exec)
	void KaijuRivalPlace(float X, float Y, float Yaw);
	/** Both get this much of their ultimate, 0 to 1. */
	UFUNCTION(Exec)
	void KaijuMeter(float Share);
	/** The played monster loses this much health, and with it nothing else. */
	UFUNCTION(Exec)
	void KaijuHurt(float Damage);
	/** The played monster gets up from a fall, enraged. */
	UFUNCTION(Exec)
	void KaijuEnrage();
	/** A building to try things on: 0 weak, 1 medium, 2 strong. bDown leaves only its rubble. */
	UFUNCTION(Exec)
	void KaijuHouse(float X, float Y, int32 Class, bool bDown);
	/** Presses a key and keeps it down, through the same path as a real one. */
	UFUNCTION(Exec)
	void KaijuHold(FName Key);
	/** Listens to PlayStation controllers without a window in front too, for testing. */
	UFUNCTION(Exec)
	void KaijuPadInBackground();
	/** Lets the game run for some seconds, saves a picture in Saved/Pictures and quits. */
	UFUNCTION(Exec)
	void KaijuShot(float After, const FString& Name);
	/** The same with several pictures, Every so many seconds. */
	UFUNCTION(Exec)
	void KaijuSeries(float After, float Every, int32 Count, const FString& Name);
	/** Records what the game sounds like for some seconds, saves it as a .wav in Saved/BouncedWavFiles and quits. */
	UFUNCTION(Exec)
	void KaijuRecord(float Seconds, const FString& Name);
	/** Gives another command later: KaijuAfter 2 KaijuTap Enter */
	UFUNCTION(Exec)
	void KaijuAfter(float Seconds, const FString& Command);
	/** Looks from another side, in degrees, and so many times as far away. */
	UFUNCTION(Exec)
	void KaijuView(float Yaw, float Distance);
	/** Looks from a fixed place, in metres and degrees. */
	UFUNCTION(Exec)
	void KaijuEye(float X, float Y, float Z, float Pitch, float Yaw, float FieldOfView);
	/** Hits the nearest building as hard as asked, the way the monster looks. */
	UFUNCTION(Exec)
	void KaijuWreck(float Damage, float Push);
	/** The weather, 0 to 1 */
	UFUNCTION(Exec)
	void KaijuStorm(float Share);

protected:
	virtual void SetupInputComponent() override;
	virtual void OnPossess(APawn* InPawn) override;

private:
	/** The first monster nobody plays, for the commands above */
	AMonsterCharacter* FindRival() const;
	/** How this player's camera frames a monster */
	FMonsterCameraStats Framing(const AMonsterCharacter& Monster) const;
	void BuildInput();
	void OnMove(const FInputActionValue& Value);
	void OnLookStick(const FInputActionValue& Value);
	void OnLookMouse(const FInputActionValue& Value);
	void OnSprint(const FInputActionValue& Value);
	void OnPress(EMonsterMove Move);
	void OnRelease(EMonsterMove Move);
	void OnLockOn();
	virtual void UpdateForceFeedback(IInputInterface* Interface, const int32 ControllerId) override;
	void OnPause();
	/** Starts the level again. Only without a match, as is the next one. */
	void OnReset();
	/** Takes over the other monster, to compare the two weights. */
	void OnSwap();
	/** Turns the view, and says by how many degrees. */
	double Turn(double Yaw, double Pitch);
	/** Whether this player's own view is on the screen, and not a scene with nothing to turn */
	bool HasView() const;
	bool IsInMatch() const;
	/** The monster this player plays, or watches */
	AMonsterCharacter* GetWatched() const;
	void OnShake(const FVector& Origin, double Strength, double Reach);
	/** Later, even over a level change. */
	void Later(float Seconds, TUniqueFunction<void()> What);

	UPROPERTY()
	TObjectPtr<UInputMappingContext> Mapping;
	UPROPERTY()
	TObjectPtr<UInputAction> Move;
	UPROPERTY()
	TObjectPtr<UInputAction> LookStick;
	UPROPERTY()
	TObjectPtr<UInputAction> LookMouse;
	UPROPERTY()
	TObjectPtr<UInputAction> Sprint;
	/** By EMonsterMove */
	UPROPERTY()
	TArray<TObjectPtr<UInputAction>> Moves;
	UPROPERTY()
	TObjectPtr<UInputAction> LockOn;
	UPROPERTY()
	TObjectPtr<UInputAction> Pausing;
	UPROPERTY()
	TObjectPtr<UInputAction> Reset;
	UPROPERTY()
	TObjectPtr<UInputAction> Swap;

	/** One bit for each move whose button is down */
	uint8 Held = 0;
	/** Seconds since the player last turned the view */
	double Untouched = 100.0;
	/** Degrees that the mouse turned it just now. Runs out by itself. */
	double Pushed = 0.0;
	/** What the controller's motors were told last */
	FForceFeedbackValues Told;
	/** What the player chose with the button. Until then it is on in a match, and off without one. */
	TOptional<bool> bWantsLock;
};
