#pragma once

#include "CoreMinimal.h"
#include "Player/KaijuControls.h"

/**
 * Who holds which controller. With one player every controller is theirs. With two, the second player has the one that joined,
 * and the first has the keyboard and every other controller.
 */
class KAIJU_API FKaijuPads
{
public:
	~FKaijuPads() { Stop(); }
	void Start();
	void Stop();

	/** Every event of every device comes through here first. Weak ones, such as a stick at rest, don't count as being used. */
	void Hear(FInputDeviceId Device, const FKey& Key, bool bStrong);
	/** 0 for the first player, 1 for the second */
	int32 PlayerOf(FInputDeviceId Device, const FKey& Key) const;

	/** What a player held last, for the names of its buttons */
	EKaijuDevice DeviceOf(int32 Player) const { return InHand[Player]; }

	/** While a second player is asked to press a button, that press must not make the controller the first player's. */
	void SetJoining(bool bNow) { bJoining = bNow; }
	/** Gives a controller to the second player. False if it is the one the first player uses, and there is another. */
	bool Join(FInputDeviceId Device);
	void ForgetSecond();
	bool HasSecond() const { return Second.IsValid(); }
	/** The controller the first player plays with, if it isn't the keyboard */
	bool IsFirst(FInputDeviceId Device) const { return First.IsValid() && Device == First; }

	/** The player whose controller went away, or nobody. Stays until it is back, or that player uses something else. */
	int32 GetMissing() const { return bGone[1] && !bGoesOn ? 1 : bGone[0] ? 0 : INDEX_NONE; }
	/** The game goes on without it. */
	void ForgetMissing() { bGone[0] = false; bGoesOn = true; }

	/** The second player's controller can only reach the game while its user looks at the game window. */
	void KeepFocus() const;
	/** Looks for controllers that were plugged in, once a second. Only for menus: empty sockets are slow to ask. */
	void LookAgain(float Dt, bool bMenu);
	/** A cable went in or out. Public for tests, which have no cable to pull. */
	void OnConnection(EInputDeviceConnectionState State, FPlatformUserId User, FInputDeviceId Device);

private:
	/** Tells the engine whose controller it is, so that vibration goes to the right one. */
	void Give(FInputDeviceId Device, int32 Player) const;
	/** Asks the engine once for each controller: sticks report every frame. */
	EKaijuDevice TypeOf(FInputDeviceId Device);

	/** Controllers that are connected and were used at least once, or are surely controllers */
	TArray<FInputDeviceId> Known;
	TArray<TPair<FInputDeviceId, EKaijuDevice>> Types;
	FInputDeviceId First = INPUTDEVICEID_NONE;
	FInputDeviceId Second = INPUTDEVICEID_NONE;
	EKaijuDevice InHand[2] = { EKaijuDevice::Keyboard, EKaijuDevice::Xbox };
	/** For each player: their controller went away and isn't back. */
	bool bGone[2] = { false, false };
	/** The second player's stays away, and everyone knows. */
	bool bGoesOn = false;
	bool bJoining = false;
	float SinceLook = 0.f;
	FDelegateHandle Watching;
};
