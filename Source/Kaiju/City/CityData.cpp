#include "City/CityData.h"

UCityData::UCityData()
{
	Weak.Health = 80.f;
	Weak.SpeedLoss = 15.f;
	Weak.CrushDamage = 100.f;

	Medium.Health = 260.f;
	Medium.SpeedLoss = 30.f;
	Medium.CrushDamage = 175.f;

	Strong.Health = 700.f;
	Strong.bStopsDead = true;
	Strong.CrushDamage = 250.f;
}
