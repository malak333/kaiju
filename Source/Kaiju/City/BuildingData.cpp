#include "City/BuildingData.h"

UBuildingData* UBuildingData::MakeBlock(EBuildingClass Class, const FVector2D& Size, double Height, double Cut)
{
	UBuildingData* Data = NewObject<UBuildingData>();
	Data->Class = Class;
	Data->Size = Size;
	Data->Height = Height;
	Data->Cut = Cut;
	FBuildingTier Tier;
	Tier.Size = Size;
	Tier.Top = Height;
	Data->Tiers = { Tier };
	return Data;
}
