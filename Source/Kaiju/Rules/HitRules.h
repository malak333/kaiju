#pragma once

#include "CoreMinimal.h"

/**
 * The rules that decide what a hit does. Plain functions of their inputs: no world, no randomness, no clock, so the same
 * hit always gives the same result on every machine. Speeds are in metres per second, as in the build plan.
 */
namespace KaijuRules
{
	/** Impacts at or below this speed don't hurt. */
	inline constexpr float SafeImpactSpeed = 15.f;

	/** Crash damage for each m/s above the safe speed. */
	inline constexpr float CrashDamagePerSpeed = 2.f;

	/** How fast the victim flies: a heavy attacker throws a light victim much further than the reverse. */
	KAIJU_API float LaunchSpeed(float MoveSpeed, float AttackerMass, float VictimMass);

	/** Damage from being thrown into something solid. */
	KAIJU_API float CrashDamage(float ImpactSpeed);

	/** Seconds both monsters freeze on impact: 0.05 for the lightest attack, up to 0.15 for the heaviest. */
	KAIJU_API float HitPause(float Damage);

	/**
	 * How far A has to move so that two bodies no longer overlap, in metres; B has to move the other way. Zero if they don't touch.
	 * Each body is a rounded bar on the ground, from its tail end to its front.
	 */
	KAIJU_API FVector2D KeepApart(const FVector2D& TailA, const FVector2D& FrontA, double RadiusA, const FVector2D& TailB, const FVector2D& FrontB, double RadiusB);
}
