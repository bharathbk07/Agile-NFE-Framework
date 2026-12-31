pipeline {
    agent any
    options { timeout(time: 10, unit: 'MINUTES') }
    stages {
        stage('Portable NFE regression') {
            steps {
                script {
                    if (isUnix()) { sh 'python3 -B -m unittest discover -s tests -v' }
                    else { bat 'python -B -m unittest discover -s tests -v' }
                }
            }
        }
        stage('Isolated evidence demo') {
            steps {
                script {
                    if (isUnix()) { sh "python3 -B -m agile_nfe pipeline-demo --output-dir nfe-output-${env.BUILD_NUMBER}" }
                    else { bat "python -B -m agile_nfe pipeline-demo --output-dir nfe-output-${env.BUILD_NUMBER}" }
                }
            }
        }
    }
    post {
        always {
            archiveArtifacts artifacts: "nfe-output-${env.BUILD_NUMBER}/**", allowEmptyArchive: true
        }
    }
}
