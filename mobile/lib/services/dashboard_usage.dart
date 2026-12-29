/// Resolves "Minutes this period" for the dashboard.
///
/// When `/api/mobile/dashboard-summary` marks `user_plans` as the source,
/// that used-minutes value is authoritative even when it is 0 (fresh period
/// after an upgrade or renewal). Calendar-month `usage_snapshots` are only a
/// fallback for accounts with no `user_plans` row. Lifetime call minutes are
/// never used for this card.
class DashboardPeriodUsage {
  final int usageMinutes;
  final int? includedMinutes;
  final int overageMinutes;
  final int? remainingMinutes;

  const DashboardPeriodUsage({
    required this.usageMinutes,
    required this.includedMinutes,
    required this.overageMinutes,
    required this.remainingMinutes,
  });
}

int? _asInt(dynamic value) {
  if (value is int) return value;
  if (value is num) return value.toInt();
  return null;
}

bool userPlansUsageIsAuthoritative(Map<String, dynamic>? summary) {
  if (summary == null) return false;
  if (summary['usage_source'] == 'user_plans' &&
      summary['usage_minutes_realtime'] is num) {
    return true;
  }
  return false;
}

DashboardPeriodUsage resolveDashboardPeriodUsage({
  required bool isPayg,
  required int? metadataIncludedMinutes,
  required int snapshotUsageMinutes,
  required int snapshotOverageMinutes,
  Map<String, dynamic>? summary,
}) {
  int? included = metadataIncludedMinutes;
  final allocated = _asInt(summary?['allocated_minutes']);
  if (allocated != null && allocated > 0 && !isPayg) {
    included = allocated;
  }

  final int usageMin;
  if (userPlansUsageIsAuthoritative(summary)) {
    usageMin = _asInt(summary!['usage_minutes_realtime']) ?? 0;
  } else if (summary?['usage_source'] == null &&
      summary?['usage_minutes_realtime'] is num &&
      (summary!['usage_minutes_realtime'] as num) > 0) {
    // Older backends omitted usage_source and only overrode snapshots when > 0.
    usageMin = (summary['usage_minutes_realtime'] as num).toInt();
  } else {
    usageMin = snapshotUsageMinutes;
  }

  int? remaining;
  if (included != null && !isPayg) {
    remaining = (included - usageMin).clamp(0, included);
  }

  return DashboardPeriodUsage(
    usageMinutes: usageMin,
    includedMinutes: included,
    overageMinutes: snapshotOverageMinutes,
    remainingMinutes: remaining,
  );
}
