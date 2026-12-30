import 'package:echodesk_mobile/utils/call_formatters.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('formats a US assistant number for outbound caller copy', () {
    expect(formatAssistantNumber('+16176137764'), '+1 (617) 613-7764');
    expect(formatAssistantNumber('6176137764'), '+1 (617) 613-7764');
  });

  test('outbound sheet says the receptionist calls from its own number', () {
    expect(
      outboundCallerCopy(receptionistName: 'Alex', phone: '+16176137764'),
      'Alex will call from +1 (617) 613-7764.',
    );
  });

  test('outbound sheet falls back when the assistant number is missing', () {
    expect(
      outboundCallerCopy(receptionistName: 'Alex', phone: ''),
      'Alex will call from their assigned number.',
    );
    expect(
      outboundCallerCopy(receptionistName: 'Alex', phone: null),
      'Alex will call from their assigned number.',
    );
  });
}
