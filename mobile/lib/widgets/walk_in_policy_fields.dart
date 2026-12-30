import 'package:flutter/material.dart';

/// Shared walk-in policy picker used in onboarding and business settings.
class WalkInPolicyFields extends StatelessWidget {
  const WalkInPolicyFields({
    super.key,
    required this.value,
    required this.noteController,
    required this.onChanged,
    this.enabled = true,
  });

  final String? value;
  final TextEditingController noteController;
  final ValueChanged<String> onChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Do you accept walk-ins?',
          style: Theme.of(context).textTheme.titleSmall,
        ),
        const SizedBox(height: 8),
        RadioListTile<String>(
          contentPadding: EdgeInsets.zero,
          title: const Text('Yes'),
          value: 'yes',
          groupValue: value,
          onChanged: enabled ? (next) => onChanged(next ?? 'yes') : null,
        ),
        RadioListTile<String>(
          contentPadding: EdgeInsets.zero,
          title: const Text('No, appointment only'),
          value: 'no',
          groupValue: value,
          onChanged: enabled ? (next) => onChanged(next ?? 'no') : null,
        ),
        RadioListTile<String>(
          contentPadding: EdgeInsets.zero,
          title: const Text('Sometimes'),
          value: 'sometimes',
          groupValue: value,
          onChanged: enabled ? (next) => onChanged(next ?? 'sometimes') : null,
        ),
        if (value == 'sometimes') ...[
          const SizedBox(height: 8),
          TextField(
            controller: noteController,
            enabled: enabled,
            maxLines: 2,
            decoration: const InputDecoration(
              labelText: 'Walk-in note (optional)',
              hintText: 'e.g. Walk-ins welcome before 2 PM if a chair is free',
            ),
          ),
        ],
      ],
    );
  }
}
