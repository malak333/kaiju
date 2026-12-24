#include "Camera/CameraRules.h"

namespace KaijuCamera
{
	double Follow(double Current, double From, double To, double Rate, double Dt)
	{
		if (Dt <= 0.0 || Rate <= 0.0)
		{
			return To;
		}
		const double Trail = (To - From) / Dt / Rate;
		return To - Trail + (Current - From + Trail) * FMath::Exp(-Rate * Dt);
	}

	double WantedFieldOfView(const FMonsterCameraStats& Stats, double Speed)
	{
		return Stats.FieldOfView + Stats.Widen * FMath::Square(FMath::Clamp(Speed / Stats.FullSpeed, 0.0, 1.0));
	}

	FVector Offset(const FMonsterCameraStats& Stats, double Yaw, double Pitch, double FieldOfView)
	{
		const auto HalfTan = [](double Fov) { return FMath::Tan(FMath::DegreesToRadians(Fov * 0.5)); };
		const double Distance = Stats.Distance * FMath::Lerp(1.0, HalfTan(Stats.FieldOfView) / HalfTan(FieldOfView), (double)Stats.KeepSize);

		// Looking up only tilts the view, or the camera would sink into the street. Looking down swings it up around the knee.
		const double Raise = FMath::DegreesToRadians(FMath::Max(0.0, Stats.RestPitch - Pitch));
		FVector Result = -FRotator(0.0, Yaw, 0.0).Vector() * Distance * FMath::Cos(Raise);
		Result.Z = Stats.KneeHeight + Distance * FMath::Sin(Raise);
		return Result;
	}
}
