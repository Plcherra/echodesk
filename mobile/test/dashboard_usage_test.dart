import 'package:flutter_test/flutter_test.dart';

import 'package:echodesk_mobile/services/dashboard_usage.dart';

void main() {
  test('uses user_plans usage of 0 after an upgrade reset', () {
    final resolved = resolveDashboardPeriodUsage(
      isPayg: false,
      metadataIncludedMinutes: 750,
      snapshotUsageMinutes: 254,
      snapshotOverageMinutes: 0,
      summary: {
        'usage_source': 'user_plans',
        'usage_minutes_realtime': 0,
        'allocated_minutes': 750,
        'total_minutes': 254.0,
      },
    );

    expect(resolved.usageMinutes, 0);
    expect(resolved.includedMinutes, 750);
    expect(resolved.remainingMinutes, 750);
  });

  test('uses allocated minutes from user_plans when metadata is stale', () {
    final resolved = resolveDashboardPeriodUsage(
      isPayg: false,
      metadataIncludedMinutes: 250,
      snapshotUsageMinutes: 180,
      snapshotOverageMinutes: 0,
      summary: {
        'usage_source': 'user_plans',
        'usage_minutes_realtime': 0,
        'allocated_minutes': 750,
      },
    );

    expect(resolved.usageMinutes, 0);
    expect(resolved.includedMinutes, 750);
    expect(resolved.remainingMinutes, 750);
  });

  test('falls back to calendar-month snapshots when user_plans is absent', () {
    final resolved = resolveDashboardPeriodUsage(
      isPayg: false,
      metadataIncludedMinutes: 250,
      snapshotUsageMinutes: 40,
      snapshotOverageMinutes: 2,
      summary: {
        'usage_source': null,
        'usage_minutes_realtime': null,
        'allocated_minutes': null,
        'total_minutes': 900.0,
      },
    );

    expect(resolved.usageMinutes, 40);
    expect(resolved.includedMinutes, 250);
    expect(resolved.overageMinutes, 2);
    expect(resolved.remainingMinutes, 210);
  });

  test('does not use lifetime call minutes when snapshots are empty', () {
    final resolved = resolveDashboardPeriodUsage(
      isPayg: false,
      metadataIncludedMinutes: 250,
      snapshotUsageMinutes: 0,
      snapshotOverageMinutes: 0,
      summary: {
        'usage_source': null,
        'usage_minutes_realtime': null,
        'total_minutes': 254.0,
      },
    );

    expect(resolved.usageMinutes, 0);
    expect(resolved.remainingMinutes, 250);
  });

  test('still prefers a positive realtime value from older backends', () {
    final resolved = resolveDashboardPeriodUsage(
      isPayg: false,
      metadataIncludedMinutes: 250,
      snapshotUsageMinutes: 10,
      snapshotOverageMinutes: 0,
      summary: {
        'usage_minutes_realtime': 18,
        'total_minutes': 18.0,
      },
    );

    expect(resolved.usageMinutes, 18);
    expect(resolved.remainingMinutes, 232);
  });

  test('keeps PAYG remaining minutes unset', () {
    final resolved = resolveDashboardPeriodUsage(
      isPayg: true,
      metadataIncludedMinutes: 0,
      snapshotUsageMinutes: 12,
      snapshotOverageMinutes: 0,
      summary: {
        'usage_source': 'user_plans',
        'usage_minutes_realtime': 12,
        'allocated_minutes': 0,
      },
    );

    expect(resolved.usageMinutes, 12);
    expect(resolved.includedMinutes, 0);
    expect(resolved.remainingMinutes, isNull);
  });
}
