#include "Body/GaitRules.h"

namespace
{
	/** m/s and degrees per second. Slower than this counts as standing. */
	constexpr double Still = 0.5;
	constexpr double StillTurn = 5.0;
	/** Shares of a stride per second at which the order of the feet changes from one pace to another. */
	constexpr double Reorder = 0.8;

	double Wrap(double Share) { return Share - FMath::FloorToDouble(Share); }
	/** From one place in a cycle to another the short way, -0.5 to 0.5 */
	double Around(double From, double To) { return Wrap(To - From + 0.5) - 0.5; }

	FVector HomeAt(const FVector& Feet, double Yaw, const FVector& Home)
	{
		return Feet + FRotator(0.0, Yaw, 0.0).RotateVector(FVector(Home.X, Home.Y, 0.0));
	}

	/** How far the body will have gone, along the curve it is turning on. */
	FVector2D Ahead(const FGaitBody& Body, double Time)
	{
		return Body.Velocity.GetRotated(FMath::Clamp(Body.YawRate * Time * 0.5, -60.0, 60.0)) * Time;
	}
}

FGaitPace KaijuRules::PaceAt(const FGaitStats& Stats, double Speed)
{
	const TArray<FGaitPace>& Paces = Stats.Paces;
	int32 Next = Paces.IndexOfByPredicate([Speed](const FGaitPace& Pace) { return Pace.Speed > Speed; });
	if (Next == 0 || Next == INDEX_NONE)
	{
		return Next == 0 ? Paces[0] : Paces.Last();
	}
	const FGaitPace& A = Paces[Next - 1];
	const FGaitPace& B = Paces[Next];
	const float T = (Speed - A.Speed) / (B.Speed - A.Speed);
	FGaitPace Mix;
	Mix.Speed = Speed;
	Mix.Stride = FMath::Lerp(A.Stride, B.Stride, T);
	Mix.Grounded = FMath::Lerp(A.Grounded, B.Grounded, T);
	Mix.Lift = FMath::Lerp(A.Lift, B.Lift, T);
	// A mixed order would be no real gait, so it takes the nearest one.
	Mix.Order = T < 0.5f ? A.Order : B.Order;
	return Mix;
}

void KaijuRules::PlantFeet(FGaitState& State, const FGaitStats& Stats, const FGaitBody& Body)
{
	const FGaitPace Pace = PaceAt(Stats, 0.0);
	State.Feet.SetNum(Body.Homes.Num());
	for (int32 I = 0; I < State.Feet.Num(); ++I)
	{
		FGaitFoot& Foot = State.Feet[I];
		Foot = FGaitFoot();
		Foot.Place = HomeAt(Body.Feet, Body.Yaw, Body.Homes[I]);
		Foot.Yaw = Body.Yaw;
		Foot.Order = Pace.Order[I];
	}
	State.bStill = true;
}

void KaijuRules::StepGait(FGaitState& State, const FGaitStats& Stats, const FGaitBody& Body, TFunctionRef<double(const FVector&)> Ground, double Dt, TArray<int32>& Landed)
{
	if (Dt <= 0.0 || State.Feet.Num() != Body.Homes.Num())
	{
		return;
	}
	const double Speed = Body.Velocity.Size();
	const FGaitPace Pace = PaceAt(Stats, Speed);
	const bool bMoving = Speed > Still || FMath::Abs(Body.YawRate) > StillTurn;

	// How far each foot is from where it should stand.
	TArray<double, TInlineAllocator<4>> Off;
	// A foot far ahead is about to be stepped over; only one left behind can't wait.
	TArray<bool, TInlineAllocator<4>> Late;
	int32 Worst = 0;
	int32 Up = 0;
	for (int32 I = 0; I < State.Feet.Num(); ++I)
	{
		const FGaitFoot& Foot = State.Feet[I];
		const FVector Away = HomeAt(Body.Feet, Body.Yaw, Body.Homes[I]) - Foot.Place;
		const double Twist = FMath::Abs(FRotator::NormalizeAxis(Body.Yaw - Foot.Yaw)) / 20.0 * Stats.Untidy;
		// Setting off, the foot left furthest behind goes first.
		Off.Add(FMath::Max(Away.Size2D(), Twist) + (Speed > Still ? 2.0 * (FVector2D(Away) | Body.Velocity.GetSafeNormal()) : 0.0));
		Worst = Off[I] > Off[Worst] ? I : Worst;
		Off[I] = FMath::Max(Away.Size2D(), Twist);
		Late.Add(Foot.bDown && Off[I] > Stats.MostReach * 0.85 && (Speed < Still || (FVector2D(Away) | Body.Velocity) > 0.0));
		Up += Foot.bDown ? 0 : 1;
	}

	if (!bMoving && Up == 0 && !Off.ContainsByPredicate([&Stats](double Distance) { return Distance > Stats.Untidy; }))
	{
		State.bStill = true;
		return;
	}
	if (State.bStill)
	{
		// It answers at once instead of waiting for a foot's turn.
		State.bStill = false;
		for (int32 I = 0; I < State.Feet.Num(); ++I)
		{
			State.Feet[I].Order = Pace.Order[I];
		}
		State.Phase = State.Feet[Worst].Order;
	}

	const double Rhythm = FMath::Max3<double>(Speed / Pace.Stride, FMath::Abs(Body.YawRate) / Stats.TurnPerStride, Stats.SlowestRhythm);
	State.Phase = Wrap(State.Phase + Rhythm * Dt);
	const double Swinging = 1.0 - Pace.Grounded;
	// A foot that can't wait hurries the ones in the air.
	const bool bHurry = Up >= Stats.MostUp && Late.Contains(true);

	for (int32 I = 0; I < State.Feet.Num(); ++I)
	{
		FGaitFoot& Foot = State.Feet[I];
		const double Change = Around(Foot.Order, Pace.Order[I]);
		Foot.Order = Wrap(Foot.Order + FMath::Clamp(Change, -Reorder * Dt, Reorder * Dt));

		if (Foot.bDown)
		{
			const bool bTurn = Wrap(State.Phase - Foot.Order) < Swinging * 0.6;
			const bool bNeeded = bMoving || Off[I] > Stats.Untidy;
			if ((!(bTurn && bNeeded) && !(Late[I] && Off[I] > Stats.MostReach)) || Up >= Stats.MostUp)
			{
				continue;
			}
			++Up;
			Foot.bDown = false;
			Foot.Swing = 0.0;
			Foot.From = Foot.Place;
			Foot.FromYaw = Foot.Yaw;
			Foot.Lift = Pace.Lift;
		}

		Foot.SwingTime = Swinging / Rhythm * (bHurry ? 0.6 : 1.0);
		Foot.Swing = FMath::Min(1.0, Foot.Swing + Dt / Foot.SwingTime);

		// It lands where the body will be, ahead of its place by half of what the body travels while the foot stands.
		const double Left = (1.0 - Foot.Swing) * Foot.SwingTime;
		const double Half = Pace.Grounded / Rhythm * 0.5;
		const double Turn = FMath::Clamp(Body.YawRate * (Left + Half), -80.0, 80.0);
		const FVector2D Until = Ahead(Body, Left);
		const FVector2D Lead = (Ahead(Body, Left + Half) - Until).GetClampedToMaxSize(Stats.MostReach * 0.9);
		FVector Goal = HomeAt(Body.Feet, Body.Yaw + Turn, Body.Homes[I]) + FVector(Until + Lead, 0.0);
		Goal.Z = Ground(Goal);

		const double Along = FMath::SmoothStep(0.0, 1.0, Foot.Swing);
		Foot.Place = FMath::Lerp(Foot.From, Goal, Along);
		// Up slowly and down hard.
		Foot.Place.Z += Foot.Lift * FMath::Sin(UE_DOUBLE_PI * FMath::Pow(Foot.Swing, 1.25));
		Foot.Yaw = Foot.FromYaw + FRotator::NormalizeAxis(Body.Yaw + Turn - Foot.FromYaw) * Along;
		if (Foot.Swing >= 1.0)
		{
			Foot.Place = Goal;
			Foot.bDown = true;
			Landed.Add(I);
		}
	}
}
