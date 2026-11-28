<?php
/*
 * The personal access token the API agent uses (run.sh): for the only user of the database the environment names,
 * a personal access client as `php artisan passport:client --personal` makes it, then that user's token, written to
 * the file given (mode 600). The release's own Passport (13.9 in 6.7.9, 10.3 in 5.6.11) makes both, as the profile
 * page's "create token" does.
 * Not printed: the app's command-line logging also writes to standard output.
 *
 *     php token.php <the release's folder> <token file>
 */
declare(strict_types=1);

$root = $argv[1] ?? '';
require $root . '/vendor/autoload.php';
$app = require $root . '/bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();

$users = FireflyIII\User::query()->orderBy('id')->get();
if (1 !== $users->count()) {
    fwrite(STDERR, sprintf("token.php: the database has %d users, not one\n", $users->count()));
    exit(2);
}
$options = ['--personal' => true, '--name' => 'assistant', '--no-interaction' => true];
// Passport 9 and later ask which user provider a client serves; the Passport of 4.7.1 has no such option
$command = Illuminate\Support\Facades\Artisan::all()['passport:client'] ?? null;
if (null !== $command && $command->getDefinition()->hasOption('provider')) {
    $options['--provider'] = 'users';
}
$done = Illuminate\Support\Facades\Artisan::call('passport:client', $options);
if (0 !== $done) {
    fwrite(STDERR, "token.php: passport:client failed\n" . Illuminate\Support\Facades\Artisan::output());
    exit(2);
}
$file = $argv[2] ?? '';
touch($file);
chmod($file, 0600);
file_put_contents($file, $users->first()->createToken('assistant')->accessToken);
