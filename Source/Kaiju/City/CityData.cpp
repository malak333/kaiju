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

	Struck = FDustBurst::Make(12, 6.f, 3.f, 4.f, 14.f, 2.f, 2.4f, 0.6f, 40, 1.1f, 22.f);
	Crumble = FDustBurst::Make(6, 5.f, 3.f, 6.f, 6.f, -2.f, 2.2f, 0.5f, 8, 0.9f, 7.f);
	Collapse = FDustBurst::Make(8, 17.f, 2.6f, 9.f, 24.f, 9.f, 5.5f, 0.9f, 6, 1.8f, 24.f);
	Smoke = FDustBurst::Make(1, 6.f, 3.4f, 2.f, 1.f, 9.f, 5.f, 0.6f, 0, 0.f, 0.f);
	Smoke.Shade = 1.f;
	Steam = FDustBurst::Make(1, 1.6f, 4.5f, 0.2f, 0.4f, 5.f, 4.f, 0.42f, 0, 0.f, 0.f);
	Steam.Shade = -1.f;
	Splash = FDustBurst::Make(12, 4.f, 2.2f, 5.f, 10.f, 14.f, 1.6f, 0.7f, 30, 0.7f, 18.f);
	Splash.Shade = -0.8f;
	Glass = FDustBurst::Make(0, 1.f, 1.f, 6.f, 0.f, 0.f, 1.f, 0.f, 26, 0.35f, 10.f);
}
