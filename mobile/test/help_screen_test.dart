import 'package:echodesk_mobile/screens/help/help_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('help names AI providers, support, and the public site',
      (tester) async {
    await tester.pumpWidget(const MaterialApp(home: HelpScreen()));
    await tester.pump();

    await tester.scrollUntilVisible(
      find.text('Calls, recording, and AI'),
      300,
    );
    expect(find.text('Calls, recording, and AI'), findsOneWidget);
    expect(find.textContaining('Deepgram'), findsOneWidget);
    expect(find.textContaining('xAI (Grok)'), findsOneWidget);
    expect(find.textContaining('Telnyx'), findsOneWidget);

    await tester.scrollUntilVisible(find.text('Contact support'), 300);
    expect(find.text('Contact support'), findsOneWidget);
    expect(find.text('echodesk.us'), findsOneWidget);
  });
}
