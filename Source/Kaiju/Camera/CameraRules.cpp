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

	double FitFieldOfView(double FieldOfView, double Aspect)
	{
		const double Narrower = Aspect / (16.0 / 9.0);
		return Narrower >= 0.99 ? FieldOfView : FMath::RadiansToDegrees(2.0 * FMath::Atan(FMath::Tan(FMath::DegreesToRadians(FieldOfView * 0.5)) * FMath::Sqrt(Narrower)));
	}

	double LockOn(const FLockOnStats& Stats, double Yaw, const FVector2D& ToRival, double Behind, double Untouched, bool bFlying, double Dt)
	{
		const double Distance = ToRival.Size();
		const double Close = FMath::SmoothStep((double)Stats.Near, (double)Stats.Far, Distance);
		const double Free = FMath::SmoothStep((double)Stats.Waits, (double)(Stats.Waits + Stats.ComesBack), Untouched);
		const double Strength = Close * Free * (bFlying ? Stats.InFlight : 1.0);
		if (Strength <= 0.0)
		{
			return Yaw;
		}
		// How far to the right of the view the line to the rival goes, and how far it may go to be seen Aside of the middle.
		const double Off = FMath::FindDeltaAngleDegrees(Yaw, FMath::RadiansToDegrees(FMath::Atan2(ToRival.Y, ToRival.X)));
		const double Sine = FMath::Min(1.0, Behind / FMath::Max(Distance, 1.0) * FMath::Sin(FMath::DegreesToRadians(Stats.Aside)));
		const double Most = FMath::Min((double)Stats.MostAside, Stats.Aside + FMath::RadiansToDegrees(FMath::Asin(Sine)));
		// Anywhere between hidden behind the own monster and out at the side is fine, so small steps don't move the picture.
		const double Side = Off >= 0.0 ? 1.0 : -1.0;
		const double Wanted = Side * FMath::Clamp(FMath::Abs(Off), Most * 0.45, Most);
		const double Turn = (Off - Wanted) * (1.0 - FMath::Exp(-Stats.Rate * Strength * Dt));
		return Yaw + FMath::Clamp(Turn, -Stats.FastestTurn * Dt, Stats.FastestTurn * Dt);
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
