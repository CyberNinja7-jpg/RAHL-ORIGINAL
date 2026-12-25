import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:rahl_universal_frontend/main.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  testWidgets('RAHL application dashboard renders', (tester) async {
    await tester.pumpWidget(const RahlApp());

    expect(find.byType(RahlApp), findsOneWidget);
    expect(find.byType(RahlDashboard), findsOneWidget);
    expect(find.text('Overview'), findsWidgets);
  });
}
