#include "Match/KaijuMatchData.h"

UKaijuMatchData::UKaijuMatchData()
{
	// Someone who has never held a controller, and wants to look at the city
	FBotSkill First;
	First.Reaction = 0.9f;
	First.Bold = 0.15f;
	First.Rest = 3.2f;
	First.Answers = 0.f;
	First.Dodges = 0.1f;
	First.Cunning = 0.f;
	First.Misjudges = 24.f;
	First.Mashing = 1.f;

	FBotSkill Third;
	Third.Reaction = 0.6f;
	Third.Bold = 0.35f;
	Third.Rest = 1.9f;
	Third.Answers = 0.15f;
	Third.Dodges = 0.35f;
	Third.Cunning = 0.2f;
	Third.Misjudges = 16.f;
	Third.Mashing = 2.5f;

	FBotSkill Eighth;
	Eighth.Reaction = 0.2f;
	Eighth.Bold = 0.95f;
	Eighth.Rest = 0.3f;
	Eighth.Answers = 0.7f;
	Eighth.Dodges = 0.92f;
	Eighth.Cunning = 0.85f;
	Eighth.Misjudges = 3.f;
	Eighth.Mashing = 7.f;

	// Faster than any person
	FBotSkill Last;
	Last.Reaction = 0.12f;
	Last.Bold = 1.f;
	Last.Rest = 0.05f;
	Last.Answers = 0.95f;
	Last.Dodges = 1.f;
	Last.Cunning = 1.f;
	Last.Misjudges = 0.5f;
	Last.Mashing = 10.f;

	// These were tried out. The levels between two of them lie on the way from one to the other.
	const TPair<int32, FBotSkill> Tried[] = { { KaijuBot::Easiest, First }, { 3, Third }, { KaijuBot::Usual, FBotSkill() }, { 8, Eighth }, { KaijuBot::Hardest, Last } };
	for (int32 Level = KaijuBot::Easiest, Next = 1; Level <= KaijuBot::Hardest; ++Level)
	{
		Next += Level > Tried[Next].Key ? 1 : 0;
		const TPair<int32, FBotSkill>& Worse = Tried[Next - 1];
		Levels.Add(KaijuBot::Blend(Worse.Value, Tried[Next].Value, float(Level - Worse.Key) / (Tried[Next].Key - Worse.Key)));
	}
}

UKaijuMatchData* UKaijuMatchData::Load(UObject* Outer)
{
	UKaijuMatchData* Data = LoadObject<UKaijuMatchData>(nullptr, TEXT("/Game/Match/DA_Match.DA_Match"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	return Data ? Data : NewObject<UKaijuMatchData>(Outer);
}
