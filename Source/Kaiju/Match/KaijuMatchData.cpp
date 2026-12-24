#include "Match/KaijuMatchData.h"

UKaijuMatchData::UKaijuMatchData()
{
	Easy.Reaction = 0.6f;
	Easy.Bold = 0.35f;
	Easy.Rest = 1.9f;
	Easy.Answers = 0.15f;
	Easy.Dodges = 0.35f;
	Easy.Cunning = 0.2f;
	Easy.Misjudges = 16.f;
	Easy.Mashing = 2.5f;

	Hard.Reaction = 0.2f;
	Hard.Bold = 0.95f;
	Hard.Rest = 0.3f;
	Hard.Answers = 0.7f;
	Hard.Dodges = 0.92f;
	Hard.Cunning = 0.85f;
	Hard.Misjudges = 3.f;
	Hard.Mashing = 7.f;
}

UKaijuMatchData* UKaijuMatchData::Load(UObject* Outer)
{
	UKaijuMatchData* Data = LoadObject<UKaijuMatchData>(nullptr, TEXT("/Game/Match/DA_Match.DA_Match"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	return Data ? Data : NewObject<UKaijuMatchData>(Outer);
}
