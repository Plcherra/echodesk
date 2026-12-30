import 'package:echodesk_mobile/utils/call_formatters.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('assistant call sheet treats a missing number as unassigned', () {
    expect(hasAssistantNumber(null), isFalse);
    expect(hasAssistantNumber(''), isFalse);
    expect(hasAssistantNumber('—'), isFalse);
    expect(hasAssistantNumber('+16176137764'), isTrue);
  });

  test('Call opens the assistant number as E.164', () {
    expect(assistantNumberE164('+16176137764'), '+16176137764');
    expect(assistantNumberE164('+1 (617) 613-7764'), '+16176137764');
    expect(assistantNumberE164('6176137764'), '+16176137764');
    expect(assistantNumberE164(''), '');
  });
}
