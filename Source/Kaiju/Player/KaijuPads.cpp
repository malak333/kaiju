#include "Player/KaijuPads.h"
#include "Framework/Application/SlateApplication.h"
#include "GenericPlatform/GenericPlatformInputDeviceMapper.h"
#include "GenericPlatform/InputDeviceRegistry.h"
#include "HAL/IConsoleManager.h"
#include "Kaiju.h"

namespace
{
	FPlatformUserId UserFor(int32 Player)
	{
		return Player == 0 ? IPlatformInputDeviceMapper::Get().GetPrimaryPlatformUser() : FPlatformUserId::CreateFromInternalId(1);
	}
}

void FKaijuPads::Start()
{
	if (!Watching.IsValid())
	{
		Watching = IPlatformInputDeviceMapper::Get().GetOnInputDeviceConnectionChange().AddRaw(this, &FKaijuPads::OnConnection);
	}
}

void FKaijuPads::Stop()
{
	if (Watching.IsValid())
	{
		IPlatformInputDeviceMapper::Get().GetOnInputDeviceConnectionChange().Remove(Watching);
		Watching.Reset();
	}
}

EKaijuDevice FKaijuPads::TypeOf(FInputDeviceId Device)
{
	// Xbox controllers come through XInput. Whatever GameInput sees is set up to be the rest, and that is PlayStation.
	for (const TPair<FInputDeviceId, EKaijuDevice>& One : Types)
	{
		if (One.Key == Device)
		{
			return One.Value;
		}
	}
	const TOptional<FInputDeviceDescriptor> Found = FInputDeviceRegistry::FindDescriptor(Device);
	const EKaijuDevice Type = Found && Found->InputDeviceName.ToString().Contains(TEXT("GameInput")) ? EKaijuDevice::PlayStation : EKaijuDevice::Xbox;
	Types.Emplace(Device, Type);
	return Type;
}

void FKaijuPads::Hear(FInputDeviceId Device, const FKey& Key, bool bStrong)
{
	if (!bStrong)
	{
		return;
	}
	const bool bPad = Key.IsGamepadKey();
	const int32 Player = PlayerOf(Device, Key);
	if (Player == 0 && (bJoining || Missing == 1) && (bPad || Key == EKeys::Mouse2D))
	{
		// Whose it is gets decided in Join. A mouse that was only touched decides nothing.
		if (bPad)
		{
			Known.AddUnique(Device);
		}
		return;
	}
	InHand[Player] = bPad ? TypeOf(Device) : EKaijuDevice::Keyboard;
	if (bPad)
	{
		Known.AddUnique(Device);
	}
	if (Player == 0)
	{
		First = bPad ? Device : INPUTDEVICEID_NONE;
	}
}

int32 FKaijuPads::PlayerOf(FInputDeviceId Device, const FKey& Key) const
{
	return Key.IsGamepadKey() && Second.IsValid() && Device == Second ? 1 : 0;
}

bool FKaijuPads::Join(FInputDeviceId Device)
{
	const bool bOther = Known.ContainsByPredicate([Device](FInputDeviceId One) { return One != Device; });
	if (Device == First && bOther)
	{
		return false;
	}
	ForgetSecond();
	Second = Device;
	Known.AddUnique(Device);
	InHand[1] = TypeOf(Device);
	if (First == Device)
	{
		First = INPUTDEVICEID_NONE;
		InHand[0] = EKaijuDevice::Keyboard;
	}
	Give(Device, 1);
	KeepFocus();
	UE_LOG(LogKaiju, Log, TEXT("Controller %d is the second player's"), Device.GetId());
	return true;
}

void FKaijuPads::ForgetSecond()
{
	if (Second.IsValid())
	{
		Give(Second, 0);
		Second = INPUTDEVICEID_NONE;
	}
	Missing = INDEX_NONE;
}

void FKaijuPads::Give(FInputDeviceId Device, int32 Player) const
{
	IPlatformInputDeviceMapper& Mapper = IPlatformInputDeviceMapper::Get();
	const FPlatformUserId Now = Mapper.GetUserForInputDevice(Device);
	if (Now.IsValid() && Now != UserFor(Player))
	{
		Mapper.Internal_ChangeInputDeviceUserMapping(Device, UserFor(Player), Now);
	}
}

void FKaijuPads::KeepFocus() const
{
	if (!Second.IsValid() || !FSlateApplication::IsInitialized())
	{
		return;
	}
	FSlateApplication& Slate = FSlateApplication::Get();
	const TSharedPtr<SWidget> Game = Slate.GetGameViewport();
	const int32 User = UserFor(1).GetInternalId();
	if (Game && Slate.GetUserFocusedWidget(User) != Game)
	{
		Slate.SetUserFocus(User, Game);
	}
}

void FKaijuPads::LookAgain(float Dt, bool bMenu)
{
	// The engine only looks for Xbox controllers when Windows reports a new device, and that can come before the driver is ready.
	static IConsoleVariable* Force = IConsoleManager::Get().FindConsoleVariable(TEXT("XInput.ForceControllerStateUpdate"));
	if (!Force)
	{
		return;
	}
	SinceLook += Dt;
	const bool bLook = bMenu && SinceLook >= 1.f;
	if (bLook)
	{
		SinceLook = 0.f;
	}
	if ((Force->GetInt() != 0) != bLook)
	{
		Force->Set(bLook ? 1 : 0, ECVF_SetByCode);
	}
}

void FKaijuPads::OnConnection(EInputDeviceConnectionState State, FPlatformUserId User, FInputDeviceId Device)
{
	if (State == EInputDeviceConnectionState::Connected)
	{
		const TOptional<FInputDeviceDescriptor> Found = FInputDeviceRegistry::FindDescriptor(Device);
		if (Found && Found->InputDeviceName.ToString().Contains(TEXT("XInput")))
		{
			Known.AddUnique(Device);
		}
		if (Device == Second)
		{
			// The engine hands every controller it finds to the first player.
			Give(Device, 1);
			Missing = Missing == 1 ? INDEX_NONE : Missing;
		}
		else if (Device == First)
		{
			Missing = Missing == 0 ? INDEX_NONE : Missing;
		}
	}
	else if (State == EInputDeviceConnectionState::Disconnected)
	{
		// Another controller may get its number.
		Types.RemoveAll([Device](const TPair<FInputDeviceId, EKaijuDevice>& One) { return One.Key == Device; });
		Known.Remove(Device);
		if (Device == Second)
		{
			Missing = 1;
		}
		else if (Device == First)
		{
			Missing = 0;
		}
	}
}
