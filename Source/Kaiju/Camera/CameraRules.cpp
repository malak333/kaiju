#include "Camera/CameraRules.h"

namespace
{
	/** How much the lock-on may do, 0 to 1, this long after the player last turned the view */
	double Free(const FLockOnStats& Stats, double Untouched)
	{
		return FMath::SmoothStep((double)Stats.Waits, (double)(Stats.Waits + Stats.ComesBack), Untouched);
	}
}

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

	FMonsterCameraStats Fit(const FMonsterCameraStats& Stats, double Aspect)
	{
		FMonsterCameraStats Result = Stats;
		const double Narrower = FMath::Clamp(Aspect / (16.0 / 9.0), 0.2, 1.0);
		const auto Shrink = [Narrower](double Degrees) { return FMath::RadiansToDegrees(FMath::Atan(FMath::Tan(FMath::DegreesToRadians(Degrees)) * FMath::Sqrt(Narrower))); };
		Result.FieldOfView = 2.0 * Shrink(Stats.FieldOfView * 0.5);
		Result.Distance = Stats.Distance * FMath::Pow(Narrower, -0.3);
		Result.LockOn.Aside = Shrink(Stats.LockOn.Aside);
		return Result;
	}

	double PastRival(const FLockOnStats& Stats, double Distance, double Behind)
	{
		const double Sine = FMath::Min(1.0, Behind / FMath::Max(Distance, 1.0) * FMath::Sin(FMath::DegreesToRadians(Stats.Aside)));
		return FMath::Min((double)Stats.MostAside, Stats.Aside + FMath::RadiansToDegrees(FMath::Asin(Sine)));
	}

	double Ahead(const FLockOnStats& Stats, double Yaw, const FVector2D& ToRival, double Untouched)
	{
		constexpr double FadesOver = 30.0;
		const double Off = FMath::FindDeltaAngleDegrees(Yaw, FMath::RadiansToDegrees(FMath::Atan2(ToRival.Y, ToRival.X)));
		const double Close = FMath::SmoothStep((double)Stats.Near, (double)Stats.Far, ToRival.Size());
		const double Seen = 1.0 - FMath::SmoothStep((double)Stats.MostAside, Stats.MostAside + FadesOver, FMath::Abs(Off));
		return Yaw + Off * Close * Free(Stats, Untouched) * Seen;
	}

	double LockOn(const FLockOnStats& Stats, double Yaw, const FVector2D& ToRival, double Behind, double Untouched, bool bFlying, double Dt)
	{
		const double Distance = ToRival.Size();
		const double Close = FMath::SmoothStep((double)Stats.Near, (double)Stats.Far, Distance);
		const double Strength = Close * Free(Stats, Untouched) * (bFlying ? Stats.InFlight : 1.0);
		if (Strength <= 0.0)
		{
			return Yaw;
		}
		// How far to the right of the view the line to the rival goes, and how far it may go to be seen Aside of the middle.
		const double Off = FMath::FindDeltaAngleDegrees(Yaw, FMath::RadiansToDegrees(FMath::Atan2(ToRival.Y, ToRival.X)));
		const double Most = PastRival(Stats, Distance, Behind);
		// Anywhere between hidden behind the own monster and out at the side is fine, so small steps don't move the picture.
		const double Side = Off >= 0.0 ? 1.0 : -1.0;
		const double Wanted = Side * FMath::Clamp(FMath::Abs(Off), Most * 0.85, Most);
		const double Turn = (Off - Wanted) * (1.0 - FMath::Exp(-Stats.Rate * Strength * Dt));
		return Yaw + FMath::Clamp(Turn, -Stats.FastestTurn * Dt, Stats.FastestTurn * Dt);
	}

	double HalfViewUp(double FieldOfView, double Aspect)
	{
		return FMath::RadiansToDegrees(FMath::Atan(FMath::Tan(FMath::DegreesToRadians(FieldOfView * 0.5)) / Aspect));
	}

	FHeadRoom HeadRoom(TConstArrayView<FVector2D> Points, double Pitch, double HalfView)
	{
		/** Share of the picture's height that stays free above the head, where the rival's health is shown */
		constexpr double Above = 0.08;
		/** The street has to stay in the picture, and a monster has to stay big. */
		constexpr double MostTilt = 8.0;
		constexpr double MostBack = 45.0;
		const double Edge = Pitch + FMath::RadiansToDegrees(FMath::Atan(FMath::Tan(FMath::DegreesToRadians(HalfView)) * (1.0 - 2.0 * Above)));
		double Over = 0.0;
		for (const FVector2D& Point : Points)
		{
			Over = FMath::Max(Over, FMath::RadiansToDegrees(FMath::Atan2(Point.Y, Point.X)) - Edge);
		}
		FHeadRoom Room;
		Room.Tilt = FMath::Min(Over * 0.6, MostTilt);
		// Below this it would take a mile, and somebody who looks so far down doesn't want to see a head.
		const double Slope = FMath::Tan(FMath::DegreesToRadians(FMath::Clamp(Edge + Room.Tilt, 8.0, 80.0)));
		for (const FVector2D& Point : Points)
		{
			Room.Back = FMath::Max(Room.Back, Point.Y / Slope - Point.X);
		}
		Room.Back = FMath::Min(Room.Back, MostBack);
		return Room;
	}

	double Level(const FMonsterCameraStats& Stats, double Pitch, double Untouched, double Dt)
	{
		const double Wanted = FMath::Clamp(Pitch, (double)(Stats.RestPitch - Stats.LockOn.LookDown), (double)(Stats.RestPitch + Stats.LockOn.LookUp));
		return FMath::Lerp(Wanted, Pitch, FMath::Exp(-Stats.LockOn.Rate * Free(Stats.LockOn, Untouched) * Dt));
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
