#include "Rules/MatchRules.h"

namespace
{
	/** Seconds after which it doesn't matter any more where a beaten monster is */
	constexpr double LongestWait = 9.0;
}

double FMatchStats::Storm(double Clock) const
{
	const double Share = FMath::Clamp(Clock / FMath::Max(1.f, FinalFallAt), 0.0, 1.0);
	// It gathers slowly, and arrives with the final fall.
	return FMath::InterpEaseInOut(0.0, 1.0, Share, 1.6f);
}

double FMatchStats::RiseShare(int32 Falls) const
{
	return RiseShares.IsEmpty() ? 0.25 : RiseShares[FMath::Clamp(Falls - 1, 0, RiseShares.Num() - 1)];
}

void FMatch::Begin(const FMatchStats& Stats, TArray<FMatchNews>& News)
{
	*this = FMatch();
	Go(EMatchPhase::Intro);
	News.Add({ EMatchEvent::IntroStarts });
}

void FMatch::Advance(const FMatchStats& Stats, const bool (&Empty)[2], double Dt, TArray<FMatchNews>& News)
{
	Time += Dt;
	for (FMatchFighter& One : Fighters)
	{
		One.RestsFor = One.bThrown ? 0.0 : One.RestsFor + Dt;
	}
	switch (Phase)
	{
	case EMatchPhase::Intro:
		if (Time >= Stats.IntroTime)
		{
			Go(EMatchPhase::Fight);
			News.Add({ EMatchEvent::FightStarts });
		}
		return;

	case EMatchPhase::Over:
		if (Time >= Stats.ResultAfter && HasSettled(Stats, Fighters[0], Time) && HasSettled(Stats, Fighters[1], Time))
		{
			Go(EMatchPhase::Result);
			News.Add({ EMatchEvent::ResultShown });
		}
		return;

	case EMatchPhase::Fight:
		break;

	default:
		return;
	}

	const double Before = Clock;
	Clock += Dt;
	if (Before < Stats.StormWarningAt && Clock >= Stats.StormWarningAt)
	{
		News.Add({ EMatchEvent::StormWarning });
	}
	if (Before < Stats.FinalFallAt && Clock >= Stats.FinalFallAt)
	{
		News.Add({ EMatchEvent::FinalFall });
	}

	bool bAnyOut = false;
	for (int32 I = 0; I < 2; ++I)
	{
		FMatchFighter& One = Fighters[I];
		if (One.bDown)
		{
			// Whoever fell before the final fall still gets up after it.
			One.DownFor += Dt;
			if (One.DownFor >= Stats.LieTime && HasSettled(Stats, One, One.DownFor))
			{
				One.bDown = false;
				News.Add({ EMatchEvent::Rises, I, Stats.RiseShare(One.Falls.Num()) });
			}
		}
		else if (Empty[I] && !One.bOut)
		{
			if (IsFinal(Stats))
			{
				One.bOut = true;
				News.Add({ EMatchEvent::KnockedOut, I });
			}
			else
			{
				One.bDown = true;
				One.DownFor = 0.0;
				One.Falls.Add(Clock);
				News.Add({ EMatchEvent::Falls, I });
			}
		}
		bAnyOut |= One.bOut;
	}

	if (bAnyOut)
	{
		OutFor += Dt;
		if (OutFor >= Stats.SameMoment || (Fighters[0].bOut && Fighters[1].bOut))
		{
			Decide(Stats, News);
		}
	}
}

bool FMatch::HasSettled(const FMatchStats& Stats, const FMatchFighter& One, double Since) const
{
	return !(One.bDown || One.bOut) || One.RestsFor >= Stats.RestTime || Since >= LongestWait;
}

void FMatch::Decide(const FMatchStats& Stats, TArray<FMatchNews>& News)
{
	bDoubleKnockout = Fighters[0].bOut && Fighters[1].bOut;
	if (!bDoubleKnockout)
	{
		Winner = Fighters[0].bOut ? 1 : 0;
	}
	else if (FMath::Abs(Fighters[0].Suffered - Fighters[1].Suffered) > Stats.EvenWithin)
	{
		Winner = Fighters[0].Suffered < Fighters[1].Suffered ? 0 : 1;
	}
	Go(EMatchPhase::Over);
	News.Add({ EMatchEvent::Decided, Winner });
}
