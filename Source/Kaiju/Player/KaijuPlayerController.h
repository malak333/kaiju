#pragma once

#include "GameFramework/PlayerController.h"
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

	/** For the console and for taking pictures: metres and degrees. */
	UFUNCTION(Exec)
	void KaijuPlace(float X, float Y, float Yaw);
	UFUNCTION(Exec)
	void KaijuLight() { OnLight(); }
	UFUNCTION(Exec)
	void KaijuHeavy() { OnHeavy(); }
	UFUNCTION(Exec)
	void KaijuSwap() { OnSwap(); }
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
	/** Gives another command later. Put it in quotes. */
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
	void BuildInput();
	void OnMove(const FInputActionValue& Value);
	void OnLookStick(const FInputActionValue& Value);
	void OnLookMouse(const FInputActionValue& Value);
	void OnSprint(const FInputActionValue& Value);
	void OnLight();
	void OnHeavy();
	/** Starts the level again. */
	void OnReset();
	/** Takes over the other monster, to compare the two weights. */
	void OnSwap();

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
	UPROPERTY()
	TObjectPtr<UInputAction> Light;
	UPROPERTY()
	TObjectPtr<UInputAction> Heavy;
	UPROPERTY()
	TObjectPtr<UInputAction> Reset;
	UPROPERTY()
	TObjectPtr<UInputAction> Swap;
};
